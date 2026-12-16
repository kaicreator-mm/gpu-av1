#!/usr/bin/env python3
"""Reconcile frozen diagnostic encoder records and actual per-source quality.
Not a formal #188 qualification or a new timed encoding benchmark."""
import argparse,hashlib,json,re,statistics,subprocess,time
from pathlib import Path
P={"bbb":("8461e66a7ef754faf368716a5358ef85789d4d6fca3002032be5c70bacf50ef3",10,520763),
   "misty":("32d18fb55dce726056d27e4b3dbbca372f32c0ea806540df225aed39d62b9849",8,1017683)}
def need(ok,m):
    if not ok:raise ValueError(m)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def pinned(p,h):
    need(sha(p)==h,str(p)+" identity")
def fields(text,pattern):
    a=re.findall(pattern,text,re.M);need(len(a)==1,"missing/ambiguous "+pattern);return a[0]
def row(root,panel,stem,wall,arm,rep,shadow):
    ivf=root/(stem+".ivf");log=root/(stem+".log");pinned(ivf,P[panel][0])
    s=log.read_text()
    frames,fps,bytes_,kbps=fields(s,r"^\s*(180)\s+(30\.00) fps\s+(\d+)\s+([\d.]+) kbps$")
    enc=int(fields(s,r"^Total Encoding Time:\s*(\d+) ms$"))
    execution=int(fields(s,r"^Total Execution Time:\s*(\d+) ms$"))
    preset=int(fields(s,r"^Svt\[info\]: SVT \[config\]: preset / tune / pred struct\s*:\s*(\d+) / PSNR / random access$"))
    need(preset==P[panel][1] and "CRF / 36" in s and "Level of Parallelism: 2" in s and "up to avx2" in s,"config")
    need(0<enc<=execution<=wall and ivf.stat().st_size==P[panel][2],"time/size")
    need(int(bytes_)==P[panel][2]-32-12*180,"payload bytes")
    return dict(panel=panel,rep=rep,arm=arm,shadow=shadow,wall_ms=wall,encode_ms=enc,execution_ms=execution,
                process_extra_ms=wall-execution,execution_minus_encode_ms=execution-enc,
                wall_fps=180000/wall,encode_fps=180000/enc,ivf_bytes=ivf.stat().st_size,bitrate_kbps=float(kbps),
                ivf_sha256=P[panel][0],log_sha256=sha(log))
def summarize(rows,arms):
    pair={(x["panel"],x["rep"],x["arm"]):x for x in rows if not x["shadow"]}
    result={}
    for arm in arms:
        rates=[];enc=[]
        for panel in P:
            for rep in range(2):
                a=pair[panel,rep,"native"];b=pair[panel,rep,arm]
                rates.append(a["wall_ms"]/b["wall_ms"]);enc.append(a["encode_ms"]/b["encode_ms"])
        result[arm]=dict(wall_ratios=rates,encode_ratios=enc,wall_median=statistics.median(rates),encode_median=statistics.median(enc),
                         wall_max=max(rates),encode_max=max(enc),target=1.10,
                         decision="NOT_ADOPTED" if statistics.median(rates)<1.10 else "REQUIRES_REVIEW")
    return result
def main(abl,res,out):
    pinned(abl/"results.json","c90dff39e2edf186b24fc780a06cde3a0af7a7d5f0bf612feb4ab775865662bb")
    pinned(res/"results.json","7750ca1c9e133b4ff7b88359bc9fb775b871dce30d74d9851c2e976f67445269")
    a=json.loads((abl/"results.json").read_text());b=json.loads((res/"results.json").read_text())
    need(a["status"]==b["status"]=="COMPLETE_DIAGNOSTIC","incomplete")
    ar=[row(abl,x["panel"],f'{x["panel"]}-{x["rep"]}-{x["arm"]}',x["wall_ms"],x["arm"],x["rep"],False) for x in a["rows"]]
    rr=[row(res,x["panel"].split("-")[0],f'{x["panel"]}-encode-{x["rep"]}-{x["mode"]}'+("-shadow" if x["shadow"] else ""),x["wall_ms"],str(x["mode"]),x["rep"],x["shadow"]) for x in b["records"] if x["kind"]=="encode"]
    need(len(ar)==16 and len(rr)==22,"coverage")
    need(len({(x["panel"],x["rep"],x["arm"],x["shadow"]) for x in ar})==16 and len({(x["panel"],x["rep"],x["arm"],x["shadow"]) for x in rr})==22,"duplicate")
    summary={"ablation":summarize(ar,("me","rd","both")),"residual":summarize(rr,("0","1","2"))}
    out.mkdir(exist_ok=False);quality={}
    for panel in P:
        f=b["manifest"]["files"][panel+"_yuv"];yuv=Path(f["path"]);pinned(yuv,f["sha256"])
        ivf=abl/(panel+"-0-native.ivf")
        stats=out/(panel+".psnr");t=time.monotonic()
        cmd=["ffmpeg","-nostdin","-v","info","-xerror","-threads","2","-c:v","libdav1d","-i",str(ivf),
             "-f","rawvideo","-pixel_format","yuv420p","-video_size","1920x1080","-framerate","30","-i",str(yuv),
             "-filter_complex_threads","1","-filter_complex",f"[0:v][1:v]psnr=stats_file={stats}","-f","null","-"]
        with (out/(panel+".quality.log")).open("w") as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120)
        wall=time.monotonic()-t
        lines=stats.read_text().splitlines();need(len(lines)==180,"PSNR frames")
        vals=[float(re.search(r"psnr_y:([\d.]+)",s)[1]) for s in lines]
        need([int(re.search(r"n:(\d+)",s)[1]) for s in lines]==list(range(1,181)),"alignment")
        agg=float(fields((out/(panel+".quality.log")).read_text(),r"PSNR y:([\d.]+) u:[\d.]+ v:[\d.]+ average:[\d.]+ min:[\d.]+ max:[\d.]+"))
        quality[panel]=dict(frames=180,source_sha256=f["sha256"],native_ivf_sha256=P[panel][0],
                           y_psnr_db=agg,min_frame_y_psnr_db=min(vals),max_frame_y_psnr_db=max(vals),
                           quality_decode_filter_wall_s=wall,psnr_stats_sha256=sha(stats),
                           candidate_delta_y_psnr_db=0,byte_delta_percent=0,new_aligned_loss_gt_2db=0)
    report=dict(status="COMPLETE_DIAGNOSTIC_NEGATIVE",ablation_rows=ar,residual_rows=rr,summary=summary,quality=quality)
    (out/"results.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(dict(summary=summary,quality=quality,streams=len(ar)+len(rr)),indent=2))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("ablation",type=Path);ap.add_argument("residual",type=Path);ap.add_argument("output",type=Path);a=ap.parse_args();main(a.ablation,a.residual,a.output)
