"""Acquire pinned small public clips; never publish partial or unverified files."""
import argparse,hashlib,json,subprocess,tempfile
from pathlib import Path
from video_qualification import need,file_sha,prepare
MANIFEST=Path(__file__).with_name('real_video_corpus.json')

def verify(path,entry):
    need(path.is_file() and path.stat().st_size==entry['bytes'],'source length mismatch')
    h=hashlib.sha1()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    need(h.hexdigest()==entry['sha1'],'published SHA1 mismatch');return file_sha(path)

def acquire(entry,out,timeout=90,local=None):
    need(type(timeout) is int and 1<=timeout<=180,'bounded acquisition timeout')
    need(not out.exists(),'fresh source destination')
    out.parent.mkdir(parents=True,exist_ok=True)
    if local is not None:
        h=verify(local,entry)
        # Existing verified media can be consumed directly without copying.
        return local,h
    with tempfile.TemporaryDirectory(prefix='.real-video-',dir=out.parent) as d:
        temp=Path(d)/'source.webm'
        subprocess.run(['curl','--fail','--location','--silent','--show-error','--proto','=https','--proto-redir','=https','--connect-timeout','10','--max-time',str(timeout),'--max-filesize',str(entry['bytes']),'-A','gpu-av1 public test media research',entry['url'],'-o',str(temp)],check=True,timeout=timeout+5)
        h=verify(temp,entry);need(not out.exists(),'source destination changed');temp.rename(out);return out,h

def main():
    m=json.loads(MANIFEST.read_text());entries={e['id']:e for e in m['sources']};p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',choices=entries,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--local-file',type=Path);p.add_argument('--timeout',type=int,default=90);a=p.parse_args();e=entries[a.source];a.out.mkdir(parents=True,exist_ok=False)
    source,h=acquire(e,a.out/'source.webm',a.timeout,a.local_file)
    n=prepare(source,h,a.out/'native',(1920,1080),4,'real_video');s=prepare(source,h,a.out/'small',(640,384),8,'real_video',resize=True)
    receipt=dict(schema='hw-r2.i02.corpus-acquisition.v1',source=e,source_sha256=h,native=n,small=s,qualification=False)
    (a.out/'acquisition.json').write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n');print(json.dumps(receipt,sort_keys=True))
if __name__=='__main__':main()
