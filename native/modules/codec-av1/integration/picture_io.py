"""Bounded host I/O overlap around the existing normative picture owner.

One prefetched source picture and one outstanding committed output at most.
Neither worker can schedule codec work, mutate references, or publish a stream.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from time import perf_counter_ns
from stream_output import need


class PictureIO:
    def __init__(self, source, sink, *, frames, frame_bytes, window=1):
        need(type(frames) is int and 1 <= frames <= 36000 and
             type(frame_bytes) is int and 0 < frame_bytes <= 1920*1080*3//2 and
             window in (1,2), 'picture I/O bounds')
        self.source=source; self.sink=sink; self.frames=frames; self.frame_bytes=frame_bytes
        self.window=window; self.reads=0; self.writes=0; self.closed=False; self.finished=False
        self.failed=False; self.read_future=None; self.write_future=None
        self.read_ns=0; self.write_ns=0; self.read_wait_ns=0; self.write_wait_ns=0
        self.read_peak=0; self.write_peak=0
        self.reader=self.writer=None
        try:
            if window==2:
                self.reader=ThreadPoolExecutor(max_workers=1,thread_name_prefix='d01-input')
                self.writer=ThreadPoolExecutor(max_workers=1,thread_name_prefix='d01-output')
                self._prefetch()
        except BaseException:
            self.close(); raise

    def _read(self,index):
        start=perf_counter_ns()
        if index==self.frames:
            data=self.source.read(1); need(data==b'', 'source trailing bytes')
        else:
            data=self.source.read(self.frame_bytes)
            need(type(data) is bytes and len(data)==self.frame_bytes, 'source truncated picture')
        return data,perf_counter_ns()-start

    def _prefetch(self):
        need(self.read_future is None and self.reads<=self.frames,'single read slot')
        self.read_future=self.reader.submit(self._read,self.reads); self.read_peak=1

    def take(self):
        need(not self.closed and not self.failed and self.reads<=self.frames,'source I/O unavailable')
        try:
            if self.reader:
                start=perf_counter_ns(); data,elapsed=self.read_future.result()
                self.read_wait_ns+=perf_counter_ns()-start; self.read_future=None
            else: data,elapsed=self._read(self.reads)
            self.read_ns+=elapsed; self.reads+=1
            if self.reader and self.reads<=self.frames: self._prefetch()
            return data
        except BaseException:
            self.failed=True; raise

    def _write(self,index,packet,recon,key,evidence):
        start=perf_counter_ns()
        self.sink.append_committed(index,packet,recon,key,evidence=evidence)
        return perf_counter_ns()-start

    def drain_output(self):
        need(not self.closed and not self.failed,'output I/O unavailable')
        try:
            if self.write_future is not None:
                start=perf_counter_ns(); self.write_ns+=self.write_future.result()
                self.write_wait_ns+=perf_counter_ns()-start; self.write_future=None
        except BaseException:
            self.failed=True; raise

    def append_committed(self,index,packet,recon,key,*,evidence=None):
        try:
            need(not self.closed and not self.failed and index==self.writes<self.frames,'ordered output I/O')
            # The owner must drain before the next normative commit. Refuse a
            # second pending output rather than silently increase the bound.
            need(self.write_future is None,'undrained committed output')
            need(type(packet) is bytes and type(recon) is bytes,'immutable output')
            if self.writer:
                self.write_future=self.writer.submit(self._write,index,packet,recon,key,deepcopy(evidence))
                self.write_peak=1
            else: self.write_ns+=self._write(index,packet,recon,key,evidence)
            self.writes+=1
        except BaseException:
            self.failed=True; raise

    def finish(self):
        need(not self.closed and not self.failed and not self.finished,'I/O finish unavailable')
        try:
            self.drain_output()
            need(self.reads==self.frames+1 and self.writes==self.frames and self.read_future is None,
                 'incomplete picture I/O')
            self.finished=True
            return dict(window=self.window,source_pictures=self.reads-1,output_pictures=self.writes,
                        prefetch_slots_peak=self.read_peak,output_slots_peak=self.write_peak,
                        source_service_ns=self.read_ns,output_service_ns=self.write_ns,
                        source_wait_ns=self.read_wait_ns,output_wait_ns=self.write_wait_ns,
                        scope='host I/O diagnostic; service intervals may overlap; not GPU timing')
        except BaseException:
            self.failed=True; raise

    def close(self):
        if self.closed:return
        self.closed=True
        # Wait for the single outstanding operation before caller closes the
        # file/sink. No worker survives an aborted codec transaction.
        try:
            if self.reader:self.reader.shutdown(wait=True,cancel_futures=True)
        finally:
            if self.writer:self.writer.shutdown(wait=True,cancel_futures=True)
        self.read_future=None; self.write_future=None

    def __enter__(self):return self
    def __exit__(self,*args):self.close()
