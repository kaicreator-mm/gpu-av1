"""Strict fixed-GOP diagnostic witness; actual decoded frame metadata, not command options."""
import json
import subprocess
from fractions import Fraction

def audit_frames(rows, *, frames, fps, gop, time_base):
    if len(rows) != frames:
        raise ValueError("GOP frame count")
    tb = Fraction(time_base)
    if tb <= 0:
        raise ValueError("invalid time base")
    keys = []
    for i, row in enumerate(rows):
        if Fraction(int(row["best_effort_timestamp"])) * tb != Fraction(i, fps):
            raise ValueError("GOP frame PTS")
        flag = row["key_frame"]
        if type(flag) is not int or flag not in (0, 1):
            raise ValueError("invalid keyframe flag")
        if flag:
            keys.append(i)
    expected = list(range(0, frames, gop))
    if keys != expected:
        raise ValueError(f"fixed GOP mismatch: actual={keys}, expected={expected}")
    return {"keyframe_indices": keys, "fixed_gop_verified": True}

def audit_gop(ffprobe, path, *, frames, fps, gop, timeout):
    data = json.loads(subprocess.check_output([
        str(ffprobe), "-v", "error", "-select_streams", "v:0",
        "-show_frames", "-show_streams",
        "-show_entries", "frame=key_frame,best_effort_timestamp:stream=time_base",
        "-of", "json", str(path)], timeout=timeout))
    if len(data["streams"]) != 1:
        raise ValueError("GOP stream count")
    return audit_frames(data["frames"], frames=frames, fps=fps, gop=gop,
                        time_base=data["streams"][0]["time_base"])
