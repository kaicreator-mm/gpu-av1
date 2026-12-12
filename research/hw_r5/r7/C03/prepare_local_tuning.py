"""CPU-only preparation of an owner-supplied local tuning excerpt.
Never transfer the source, path, or raw video off the host. This is not
encoder qualification and does not acquire a GPU or consume a GPU trial.
"""
import hashlib,json,os,shutil,statistics,subprocess,sys,time
from pathlib import Path

W,H,FPS,FRAMES,GOP=1920,1080,30,720,120
FRAME=W*H*3//2
def need(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1<<20),b""):h.update(b)
    return h.hexdigest()
def exact(f,n):
    b=f.read(n)
    need(len(b)==n,"decoded frame extent")
    return b
def prepare(inventory,out):
    need(out.parent.is_dir() and not out.exists() and not out.is_symlink(),"exclusive output")
    need(shutil.disk_usage(out.parent).free>=FRAMES*FRAME+(20<<30),"disk reserve")
    inv=json.loads(inventory.read_text())
    rows=[x for x in inv["candidates"] if x["id"]=="CAM-TUNE-02"]
    need(len(rows)==1 and rows[0]["role"]=="tuning_candidate_unadmitted","source inventory")
    item=rows[0];source=Path(item["path"]);meta=item["metadata"]
    need(source.is_file() and source.resolve().is_relative_to(Path("/mnt/e/Camera").resolve()),"local source scope")
    need(meta["streams"]==[dict(codec_name="av1",width=W,height=H,pix_fmt="yuv420p",r_frame_rate="30/1")],"source format")
    def identity():
        s=source.stat();return (s.st_size,s.st_mtime_ns,s.st_ino,s.st_dev)
    before=identity();need(before[0]==int(meta["format"]["size"]),"inventory size")
    out.mkdir(mode=0o700)
    raw=out/"tuning.yuv";partial=out/"tuning.partial"
    hashes=[];deltas=[];previous=None;whole=hashlib.sha256();gophash=hashlib.sha256()
    start=time.monotonic_ns()
    command=["ffmpeg","-nostdin","-v","error","-xerror","-threads","4","-c:v","libdav1d","-i",str(source),
             "-map","0:v:0","-an","-sn","-dn","-frames:v",str(FRAMES),"-pix_fmt","yuv420p","-fps_mode","passthrough","-f","rawvideo","pipe:1"]
    try:
        with (out/"decode.private.log").open("xb") as log,partial.open("xb") as dst:
            with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=log) as proc:
                try:
                    local=[]
                    for i in range(FRAMES):
                        b=exact(proc.stdout,FRAME);dst.write(b);whole.update(b);gophash.update(b)
                        luma=b[:W*H:128]
                        if i%GOP and previous is not None:
                            local.append(sum(abs(a-c) for a,c in zip(luma,previous))/len(luma))
                        previous=luma
                        if (i+1)%GOP==0:
                            hashes.append(gophash.hexdigest());gophash=hashlib.sha256()
                            deltas.append(dict(first_frame=i+1-GOP,mean_sampled_luma_delta=round(statistics.mean(local),4),
                                               median_sampled_luma_delta=round(statistics.median(local),4)))
                            local=[]
                    need(proc.stdout.read(1)==b"" and proc.wait(timeout=30)==0,"decoder completion")
                except BaseException:
                    if proc.poll() is None:proc.kill()
                    proc.wait()
                    raise
            dst.flush();os.fsync(dst.fileno())
        need(identity()==before and partial.stat().st_size==FRAMES*FRAME and sha(partial)==whole.hexdigest(),"source/excerpt identity")
        report=dict(schema="r7.c03.local-tuning-excerpt.v1",source_id=item["id"],frames=FRAMES,width=W,height=H,fps=FPS,
                    first_decoded_frame=0,normalized_sha256=whole.hexdigest(),normalized_bytes=FRAMES*FRAME,
                    gop_sha256=hashes,gop_motion_proxy=deltas,preparation_wall_ns=time.monotonic_ns()-start,
                    source_inventory_sha256=sha(inventory),original_file_full_hash=None,
                    source_identity_scope="inventory, size, mtime/inode stability; full original not hashed",
                    scope="CPU-only tuning input preparation; sampled luma delta is not encode cost or quality",
                    holdout=False,formal_authority=False,physical_qualification=False)
        os.link(partial,raw);partial.unlink()
        with (out/"report.json").open("x") as f:json.dump(report,f,sort_keys=True,indent=2);f.write("\n")
        return report
    except BaseException:
        partial.unlink(missing_ok=True);raw.unlink(missing_ok=True)
        raise

if __name__=="__main__":
    try:print(json.dumps(prepare(Path(sys.argv[1]),Path(sys.argv[2])),sort_keys=True))
    except Exception as e:
        # Do not print path-bearing subprocess exceptions.
        print("tuning preparation failed:",type(e).__name__,file=sys.stderr);sys.exit(1)
