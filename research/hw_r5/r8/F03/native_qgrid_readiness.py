"""Short same-source CPU rate/quality readiness sweep; never a formal B00 run."""
import pathlib,subprocess,json,hashlib,sys,struct,re
d=pathlib.Path(sys.argv[1]);root=d/"readiness-grid";root.mkdir()
exe=d/"build/gpu-av1-native";alg="/home/cc/build/hw-r5-r6/a01-runtime-g1/native-current-build/native.so"
def sha(p):
 with pathlib.Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def call(cmd,log):
 with log.open("x") as f:return subprocess.run(list(map(str,cmd)),stdout=f,stderr=subprocess.STDOUT,timeout=40).returncode
rows=[]
for name,w,h,qs,src in (("motion",640,384,(8,32),pathlib.Path("/home/cc/build/hw-r5-r8/F01/original-mixed-g2/sd-motion.yuv")),("bbb-hd2",1920,1080,(8,32,56,80,104,128,152,176,192,208,232,252),d.parent/"native-qgrid-g2/cpu-admitted/bbb-hd2.yuv")):
 for q in qs:
  key=f"{name}-{q}";out=root/key;log=root/(key+".log")
  rc=call([exe,"encode-declared-gop-q-stream",alg,src,out,2,w,h,1,2,q],log)
  row=dict(source=name,q=q,exit=rc,source_sha256=sha(src),log_sha256=sha(log))
  if rc:row.update(status="HOLD",error=log.read_text().strip());assert not out.exists()
  else:
   ivf=out/"encoded.ivf";recon=out/"recon.yuv";data=ivf.read_bytes();off=32;sizes=[]
   for i in range(2):
    size,ts=struct.unpack_from("<IQ",data,off);assert ts==i;off+=12+size;sizes.append(size)
   assert off==len(data) and max(sizes)<=(12500 if w==640 else 50000)
   row.update(ivf_sha256=sha(ivf),recon_sha256=sha(recon),packet_bytes=sizes,payload_bps=sum(sizes)*120)
   for dec in ("libdav1d","libaom-av1"):
    target=root/(key+"-"+dec+".yuv")
    ret=call(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",dec,"-i",ivf,"-pix_fmt","yuv420p","-f","rawvideo",target],root/(key+"-"+dec+".log"))
    row[dec]=ret==0 and target.exists() and sha(target)==row["recon_sha256"]
    if target.exists():target.unlink()
   metric=root/(key+"-psnr.log")
   cmd=["ffmpeg","-nostdin","-hide_banner","-threads","1","-filter_complex_threads","1"]
   for p in (src,recon):cmd+=["-f","rawvideo","-pixel_format","yuv420p","-video_size",f"{w}x{h}","-framerate","30","-i",p]
   ret=call(cmd+["-filter_complex","[0:v][1:v]psnr","-f","null","-"],metric)
   a=re.findall(r"average:([\d.]+|inf)",metric.read_text());assert ret==0 and a
   row["psnr_db"]=float(a[-1]) if a[-1]!="inf" else "inf"
   row["status"]="PASS" if row["libdav1d"] and row["libaom-av1"] else "HOLD"
  rows.append(row);print(json.dumps(row),flush=True)
with (root/"report.json").open("x") as f:json.dump(dict(scope="same-source 2-frame readiness only, no formal authority or anchor comparison",formal_authority=False,rows=rows),f,sort_keys=True)
print("REPORT",sha(root/"report.json"))
