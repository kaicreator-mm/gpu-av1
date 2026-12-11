"""Approved B00 exact matrix executor, one contiguous four-arm group per invocation.
No candidate, holdout media, anchor selection or product qualification.
Run in dedicated bounded systemd service on cc. No GPU context.
"""
import argparse,fcntl,json,os,shutil,socket,subprocess,threading,time
from pathlib import Path
from benchmark_core import measure_point,need,sha256
from comparator_matrix import plan,digest,summarize
from source_admission import pin_tools
from readiness_packet import prepare
from holdout_gate import validate_commitments
from host_resource_gate import snapshot,admit_host,GIB
from resource_policy import formal_host_window,verify_prefix_resource,OWNER_RESOURCE_REF
from lease_admission import acquire_shared,MAX_WAIT_SECONDS

PROTOCOL="a53273c5b090057da6745ef73e11045738c1fa02e0efecf4c1e7b417c9e03857"
TUNING="970f342bb7160da6d1223029f7b0491d2aea18cfb09bb174ab8d790a8b402115"
MATRIX="9eedaba908c5c3afc13dcc0b5fc1f8304fae045286e9416e6106ce216e4f7e03"
CUSTODY="9121f114ed70d245c22aa3b19b0e5999a39ac393cf469ad2a03bc9a63902a4a8"
COMMITMENTS=[
{"family":"holdout-1908e574d3b237c2","source_sha256":"30310d4e3633bfe68169d456078f995714e43f06127a0322b0931f7deecce60c","normalized_sha256":"568cc0cfb2440cb4242277f116b36fc367a1b16f05541a48daa1bc3970b50890"},
{"family":"holdout-c7fd9c3bde1dddf1","source_sha256":"f1822cdda778169101d2eea416eb0812439d3dee8c2e80f15d05aeab4c7640d2","normalized_sha256":"da2caee61d42b8c0a8eee411fd0ef9e8b02adc7d7ec7382387a6440816c74636"}]

def exact_plan(protocol,tuning):
    matrix=plan(protocol,tuning)
    need(digest(protocol)==PROTOCOL and digest(tuning)==TUNING and digest(matrix)==MATRIX,"unapproved plan")
    need(matrix["run_count"]==144,"matrix extent")
    custody=validate_commitments(tuning["families"],COMMITMENTS)
    need(custody["commitments_sha256"]==CUSTODY,"custody drift")
    return matrix

def cgroup():
    line=Path("/proc/self/cgroup").read_text().strip()
    need(line.startswith("0::/") and line.endswith(".service"),"dedicated service required")
    p=Path("/sys/fs/cgroup")/line[4:]
    def val(k):return int((p/k).read_text().strip())
    events=dict((k,int(v)) for k,v in (x.split() for x in (p/"memory.events").read_text().splitlines()))
    return dict(memory_max=val("memory.max"),memory_peak=val("memory.peak"),swap_max=val("memory.swap.max"),
                swap_current=val("memory.swap.current"),pids_max=val("pids.max"),events=events,affinity=sorted(os.sched_getaffinity(0)))

def check_limits(s):
    need(0<s["memory_max"]<=48*GIB and s["memory_peak"]<=s["memory_max"] and s["swap_max"]==s["swap_current"]==0,"cgroup memory/swap")
    need(s["affinity"]==list(range(16)) and 0<s["pids_max"]<=1024,"CPU/task cap")
    need(all(s["events"][k]==0 for k in ("max","oom","oom_kill")),"cgroup memory event")

def gpu_idle():
    s=subprocess.check_output(["nvidia-smi","--query-compute-apps=pid","--format=csv,noheader,nounits"],text=True,timeout=10)
    need(not s.strip(),"GPU compute active")

def write(path,obj):
    with Path(path).open("x") as f:
        json.dump(obj,f,sort_keys=True,indent=2,allow_nan=False);f.write("\n");f.flush();os.fsync(f.fileno())

def verified_prefix(root,matrix):
    rows=[]
    for row in matrix["runs"]:
        d=root/f'{row["ordinal"]:03d}-{row["run_id"]}'
        if not d.exists():break
        env=json.loads((d/"envelope.json").read_text())
        need(env["run_id"]==row["run_id"] and env["ordinal"]==row["ordinal"] and env["matrix_sha256"]==MATRIX,"prefix identity")
        need(sha256(d/"receipt.json")==env["receipt_sha256"] and sha256(d/"output.ivf")==env["result"]["ivf_sha256"],"prefix artifact drift")
        need(json.loads((d/"receipt.json").read_text())==env["result"],"prefix receipt mismatch")
        verify_prefix_resource(env);check_limits(env["cgroup"])
        rows.append(env)
    need(len(rows)%4==0,"partial group HOLD; retain failure, no automatic resume")
    need(len(list(root.glob("[0-9][0-9][0-9]-*")))==len(rows),"unexpected or incomplete run directory")
    return rows

def run_group(protocol,tuning,pins_path,root,admission_wait=0):
    need(socket.gethostname().split(".")[0]=="cc","wrong host")
    need(type(admission_wait) is int and 0<=admission_wait<=MAX_WAIT_SECONDS,"admission wait bound")
    matrix=exact_plan(protocol,tuning)
    root=Path(root).resolve();root.mkdir(parents=True,exist_ok=True)
    with (root/"controller.lock").open("a") as controller:
        fcntl.flock(controller,fcntl.LOCK_EX|fcntl.LOCK_NB)
        previous=verified_prefix(root,matrix)
        if len(previous)==144:
            print("B00_MATRIX_ALREADY_COMPLETE",flush=True);return
        ff,fp=(str(Path(shutil.which(n)).resolve()) for n in ("ffmpeg","ffprobe"))
        pins=json.loads(Path(pins_path).read_text())
        check_limits(cgroup())
        fam={f["family"]:f for f in tuning["families"]}
        with Path("/home/cc/.cache/v100-shared-lease/lease.lock").open("a") as shared,Path("/home/cc/build/gpu-av1-physical.lock").open("a") as project:
            print("B00_ADMISSION_WAIT",admission_wait,"seconds",flush=True)
            waited=acquire_shared(shared,admission_wait)
            fcntl.flock(project,fcntl.LOCK_EX|fcntl.LOCK_NB)
            gpu_idle()
            # Fresh host and source/tool admission AFTER queueing; no measured
            # interval includes the wait, and no prior proof authorizes work.
            proof=prepare(protocol,tuning,pins_path)
            need(proof["matrix_sha256"]==MATRIX,"readiness drift")
            first=snapshot();limits=cgroup();check_limits(limits)
            admit_host(first,host_bytes=limits["memory_max"],pinned_bytes=0,threads=16)
            gpu_idle()
            print("B00_ADMISSION_PASS",waited,"ns",flush=True)
            for row in matrix["runs"][len(previous):len(previous)+4]:
                out=root/f'{row["ordinal"]:03d}-{row["run_id"]}'
                before=snapshot();samples=[before];errors=[];stop=threading.Event()
                def monitor():
                    while not stop.wait(1):
                        try:samples.append(snapshot())
                        except Exception as e:errors.append(str(e));return
                worker=threading.Thread(target=monitor,daemon=True);worker.start()
                try:
                    need(pin_tools(ff,fp)==pins,"pre-run toolchain drift")
                    gpu_idle()
                    result=measure_point(ff,fp,fam[row["family"]]["path"],out,
                        source_sha=row["source_sha256"],ffmpeg_sha=pins[ff]["sha256"],ffprobe_sha=pins[fp]["sha256"],
                        w=row["width"],h=row["height"],frames=row["frames"],fps=row["fps"],gop=row["gop"],threads=row["threads"],arm=row["arm"],crf=row["crf"],timeout=120)
                    need(pin_tools(ff,fp)==pins,"post-run toolchain drift")
                    gpu_idle()
                finally:
                    stop.set();worker.join()
                need(not errors,"resource monitor failure")
                samples.append(snapshot());window=formal_host_window(samples);after=cgroup();check_limits(after)
                need(all(after[k]==limits[k] for k in ("memory_max","swap_max","pids_max","affinity")),"cgroup drift")
                env=dict(run_id=row["run_id"],ordinal=row["ordinal"],matrix_sha256=MATRIX,result=result,
                         receipt_sha256=sha256(out/"receipt.json"),host_window=window,cgroup=after,
                         resource_samples=samples,owner_ref="#99/7580895118",custody_ref="#99/7581733290",
                         owner_resource_ref=OWNER_RESOURCE_REF)
                write(out/"envelope.json",env);previous.append(env)
                print("B00_POINT_PASS",row["ordinal"],row["arm"],row["crf"],result["throughput_fps"],result["psnr_db"],result["bitrate_bps"],flush=True)
        need(len(previous)%4==0,"group incomplete")
        if len(previous)==144:write(root/"matrix-summary.json",summarize(matrix,previous))
        print("B00_GROUP_PASS",len(previous),"/144",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for n in ("protocol","tuning","pins","out"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--admission-wait",type=int,default=0,choices=range(MAX_WAIT_SECONDS+1))
    a=p.parse_args()
    run_group(json.loads(a.protocol.read_text()),json.loads(a.tuning.read_text()),a.pins,a.out,a.admission_wait)
