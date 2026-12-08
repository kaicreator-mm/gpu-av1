set -euo pipefail
D=/home/cc/build/hw-r5-m68b-contention.4DUtbC
M=/home/cc/build/hw-r5-m61-stream.bRHRae
cd "$D"
B="$D/build/modules/scheduler/execution/hetero_contention_real"
C=/home/cc/build/hw-r4-e02.pevGAw/resident.cubin
L=/home/cc/build/hw-r4-e02.pevGAw/pinned-native.so
V=/home/cc/media/VID_20251219_081113.mp4
exec 8>/home/cc/.cache/v100-shared-lease/lease.lock
flock -n 8 || exit 77
exec 9>/home/cc/build/gpu-av1-physical.lock
flock -n 9 || exit 77
idle(){ [[ $(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits | tr -d ' ') == 0,0 ]] && [[ -z $(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits) ]]; }
wait_idle(){ local attempt; for attempt in $(seq 1 15); do if idle; then return 0; fi; sleep 1; done; return 77; }
wait_idle
mkdir -p media runs
grep -E 'pswpin|pswpout' /proc/vmstat > swap-before.txt
for t in 420 550;do
 ffmpeg -hide_banner -loglevel error -xerror -err_detect explode -ss "$t" -c:v libdav1d -i "$V" -map 0:v:0 -an -frames:v 9 -pix_fmt yuv420p -f rawvideo "$D/media/$t.yuv" 2>"$D/media/$t.decode.log"
 cmp -n 8864640 "$D/media/$t.yuv" "$M/media/$t.stream.yuv"
 test "$(stat -c %s "$D/media/$t.yuv")" = 8864640
 for j in $(seq 0 7);do cmp "$M/oracle/$t-cpu-recreate-$j.bin" "$M/oracle/$t-cpu-reuse-$j.bin";done
done
/usr/bin/sha256sum source.txt protocol.txt run.sh "$B" "$C" "$L" media/*.yuv "$M/oracle/"{420,550}-cpu-{recreate,reuse}-[0-7].bin > frozen.sha256
run(){
 local t="$1" arm="$2" lanes="$3" order="$4";wait_idle
 local tag="$D/runs/$t-$arm-$lanes-$order"
 cat /proc/loadavg > "$tag.load"
 /usr/bin/time -v -o "$tag.resource" "$B" "$C" "$L" "$D/media/$t.yuv" "$M/oracle/$t-cpu-recreate-" 8 "$arm" "$lanes" 24 physical 32 "$order" > "$tag.json" 2>"$tag.stderr" || { cat "$tag.stderr"; exit 1; }
 echo "PASS $t $arm $lanes $order"
}
for t in 420 550;do
 if [[ $t == 420 ]];then arms='C G H D HD CG CHD GHD CGHD';lanes='2 4 6';orders='cpu device interleave';else arms='CGHD GHD CHD CG HD D H G C';lanes='6 4 2';orders='interleave device cpu';fi
 for arm in $arms;do run "$t" "$arm" 4 interleave;done
 for n in $lanes;do for order in $orders;do
  if [[ $n == 4 && $order == interleave ]];then continue;fi
  run "$t" CGHD "$n" "$order"
 done;done
done
wait_idle
grep -E 'pswpin|pswpout' /proc/vmstat > swap-after.txt
diff swap-before.txt swap-after.txt
/usr/bin/sha256sum -c frozen.sha256 > verify.log
echo DONE
