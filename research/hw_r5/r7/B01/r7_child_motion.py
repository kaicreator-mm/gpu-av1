"""Opt-in resident motion candidate; default provider and fractional ABI unchanged."""
import struct
from hashlib import sha256
from pathlib import Path
from driver import I
from partition_motion_gpu import PartitionMotionGPU, CHUNK, need
from partition_mv import legal

KERNEL_SHA = "245eb038f5bd5f8a9c56cc44ba193c0ea08d58b0b22ede9116e0f5f509e09f95"
SB_CHUNK = CHUNK // 5

def motion_source_with_child_reuse(root, spec, compact):
    from expanded_motion import motion_source
    kernel = Path(__file__).with_name("partition_child_reuse.cu").read_bytes()
    need(sha256(kernel).hexdigest() == KERNEL_SHA, "child motion kernel pin")
    return motion_source(root, spec, compact) + "\n" + kernel.decode("utf-8")

class ChildReuseMotionGPU(PartitionMotionGPU):
    """Consumes the inherited owner, source pointer, stream, epoch and fractional path."""
    def __init__(self, owner, **kwargs):
        super().__init__(owner, **kwargs)
        need(CHUNK % 5 == 0 and len(self.blocks) % 5 == 0, "child motion layout")
        d = owner.d
        self.score = d.function("r7_partition_score_children")
        self.reduce = d.function("r7_partition_reduce_children")
        count = min(len(self.blocks)//5, SB_CHUNK)
        sizes = list(self.sizes)
        sizes[2] = count * 4 * 289 * 4
        self.sizes = tuple(sizes)
        # Preserve inherited fractional scratch bound; conservative max.
        self.scratch = max(self.scratch,
            d.scratch_bound(self.score, count*4*289, 128),
            d.scratch_bound(self.reduce, count*5, 1))

    def search(self, raw, ref, x, y, size, radius):
        o = self.owner
        epoch = o.epoch.active
        need(epoch is not None and epoch[1] >= 0 and radius == 16, "motion search epoch/radius")
        need(type(raw) is bytes and type(ref) is bytes and len(raw) == len(ref) == self.source_bytes, "motion frame bytes")
        if self.pair is None:
            need(sha256(ref).digest() == o.epoch.reference_digest, "motion reference digest")
            d,p = o.d,self.ps
            w,h = self.g
            if self.shared_source:
                f = o.source_frame
                need(f.frame == epoch[0] and f.pixels is raw and not f.failed and not f.retired and p[0] is o.source_ptr, "shared motion source epoch/identity")
            else:
                d.upload(p[0], raw)
            d.upload(p[1], ref)
            n = len(self.blocks)
            launches = 0
            for first in range(0, n//5, SB_CHUNK):
                count = min(SB_CHUNK, n//5-first)
                d.invoke(self.score, count*4*289, 128, [p[0],p[1],p[2],I(w),I(h),I(first)], o.stream)
                d.invoke(self.reduce, count*5, 1, [p[2],p[3],I(first)], o.stream)
                launches += 2
            d.record(o.done, o.stream)
            d.event_sync(o.done)
            result = d.download(p[3], self.sizes[3])
            need(len(result) == self.sizes[3], "motion result length")
            table = {}
            for block,(dy,dx,e) in zip(self.blocks,struct.iter_unpack("<iii",result)):
                a,b,k = block
                v = (dy,dx)
                need(v != (0,0) and legal(v,a,b,k,self.g,16) and 0 <= e <= k*k*3//2*65025, "motion result domain")
                table[block] = (v,e)
            self.table,self.pair = table,(epoch,raw,ref)
            if self.fractional:
                self.refine_frame()
            self.stats["frames"] += 1
            self.stats["computed_blocks"] += n
            self.stats["launches"] += launches
            self.stats["upload_bytes"] += (1 if self.shared_source else 2)*self.source_bytes
            self.stats["download_bytes"] += self.sizes[3]
        need(self.pair[0] == epoch and self.pair[1] is raw and self.pair[2] is ref, "stale motion pair")
        need((x,y,size) in self.table, "motion block geometry")
        self.stats["searches"] += 1
        return self.table[x,y,size]

    def report(self):
        r = super().report()
        r.update(integer_strategy="r7_child_reuse", score_ctas=self.stats["frames"]*len(self.blocks)//5*4*289,
                 integer_scratch_bytes=self.sizes[2], sb_chunk=SB_CHUNK)
        return r
