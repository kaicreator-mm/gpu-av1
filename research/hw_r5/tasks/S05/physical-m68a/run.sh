set -euo pipefail
D=/home/cc/build/hw-r5-m68-ready-supply.v05S0Z
M=/home/cc/build/hw-r5-m61-stream.bRHRae
cd "$D"
B="$D/build/modules/scheduler/execution/hetero_lifetime_cross_frame_real"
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
test -s source.txt
mkdir -p media runs
cp "$M/calibration.tsv" .
grep -E 'pswpin|pswpout' /proc/vmstat > swap-before.txt
for t in 420 550;do
 ffmpeg -hide_banner -loglevel error -xerror -err_detect explode -ss "$t" -c:v libdav1d -i "$V" -map 0:v:0 -an -frames:v 129 -pix_fmt yuv420p -f rawvideo "$D/media/$t.yuv" 2>"$D/media/$t.decode.log"
 cmp "$D/media/$t.yuv" "$M/media/$t.stream.yuv"
 for j in $(seq 0 127);do cmp "$M/oracle/$t-cpu-recreate-$j.bin" "$M/oracle/$t-cpu-reuse-$j.bin";done
done
/usr/bin/sha256sum source.txt protocol.txt run.sh calibration.tsv "$B" "$C" "$L" media/*.yuv "$M/oracle/"*.bin > frozen.sha256
for t in 420 550;do
 for pressure in tight roomy;do
  i=0
  for order in 'baseline independent coalesce' 'coalesce independent baseline';do
   i=$((i+1))
   for arm in $order;do
    wait_idle
    tag="$D/runs/$t-$pressure-$i-$arm"
    /usr/bin/time -v -o "$tag.resource" env -u HPM_TRACE -u HPM_ENGINE -u HPM_SERIAL HPM_FIXED=1 HPM_SCHEDULE="$arm" "$B" "$C" "$L" "$D/media/$t.yuv" "$M/oracle/$t-cpu-recreate-" 128 bound "$tag" "$pressure" "$D/calibration.tsv" > "$tag.json" 2>"$tag.stderr" || { cat "$tag.stderr"; exit 1; }
    echo "PASS $t $pressure $i $arm"
   done
  done
 done
done
wait_idle
grep -E 'pswpin|pswpout' /proc/vmstat > swap-after.txt
diff swap-before.txt swap-after.txt
/usr/bin/sha256sum -c frozen.sha256 > verify.log
echo DONE
