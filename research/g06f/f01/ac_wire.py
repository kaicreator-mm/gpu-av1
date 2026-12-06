#!/usr/bin/env python3
"""G06-F bounded AC intra encoder. E02 source remains unchanged."""
import sys
import json
import base64
import struct
import hashlib
import math
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parents[1]
sys.path.insert(0, str(RESEARCH / "g06e"))
import dc_wire as dc
import inverse_scalar as inverse
sys.path.insert(0, str(RESEARCH / "g06d"))
import wire as prior

W, H, FRAME = prior.W, prior.H, prior.FRAME
SCAN = [0, 1, 32, 64, 33, 2, 3, 34, 65, 96, 128, 97, 66, 35, 4, 5]
SCAN_SET = frozenset(SCAN)
QINDEX = 128
DC_ABS_MAX = 1023
AC_ABS_MAX = 63
RD_LAMBDA = 128.0  # diagnostic SSE units per estimated coded bit; fixed before holdout
UNIFORM = [16384, 32768]
MAX_RAW = 16 * 1024 * 1024
MAX_OUTPUT = 16 * 1024 * 1024
MAX_SYMBOLS_PER_FRAME = 12000
MAX_TILE_BYTES = 65536
MAX_FRAME_BYTES = 65536
MAX_CPB_BITS = 1500000
MAX_BITRATE = 1500000
CDF_PATH = HERE / "cdf_tables.json"


def need(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def round_ratio(numerator, denominator):
    need(denominator > 0, "non-positive basis norm")
    if numerator >= 0:
        return (numerator + denominator // 2) // denominator
    return -((-numerator + denominator // 2) // denominator)


def load_cdf():
    raw = CDF_PATH.read_bytes()
    value = json.loads(raw)
    need(value.get("schema") == "gpu-av1-g06f-f01-cdf-v1", "CDF schema")
    need(value.get("spec_commit") == "4f2ff41559ab4ac241d1957a17e1f1c2814e26d2", "CDF spec pin")
    need(value.get("qindex") == QINDEX and value.get("coeff_cdf_q_ctx") == 3, "CDF q context")
    need(value.get("scan_prefix_16") == SCAN, "CDF scan prefix")
    return value, sha(raw)


CDF, CDF_SHA256 = load_cdf()


def scan_for(size):
    need(size in (16,32,64),"transform size")
    return SCAN if size>=32 else [p//32*16+p%32 for p in SCAN]

def validate_coeff(coeff,size=32):
    scan=scan_for(size);length=min(size,32)**2
    # Keep the strict exact-int contract, including rejection of bool and
    # floating zero. C-level map/list equality and count avoid per-element
    # Python generator dispatch on the dense, mostly-zero coefficient array.
    need(len(coeff)==length and list(map(type,coeff))==[int]*length,"coefficient shape/type")
    need(abs(coeff[0])<=DC_ABS_MAX,"DC magnitude cap")
    need(all(abs(coeff[p])<=AC_ABS_MAX for p in scan[1:]),"AC magnitude cap")
    if type(coeff) in (list,tuple):
        need(coeff.count(0)+sum(coeff[p]!=0 for p in scan)==length,"outside scan prefix")
    else:
        positions=frozenset(scan)
        need(all(v==0 for p,v in enumerate(coeff) if p not in positions),"outside scan prefix")


def try_inverse(size, coeff, prediction, ordinal,qindex=QINDEX):
    validate_coeff(coeff,size)
    result = inverse.inverse({
        "size": size,
        "qindex": qindex,
        "ordinal": ordinal,
        "coeff": coeff,
        "prediction": prediction,
    })
    if result.get("status") == "NONCONFORMING_ARITHMETIC":
        return None
    need(result.get("status") == "OK", "unexpected E01 inverse status")
    return result


def inverse_block(size, coeff, prediction, ordinal,qindex=QINDEX):
    result = try_inverse(size, coeff, prediction, ordinal,qindex)
    need(result is not None, "E01 inverse rejected F01 candidate")
    return result


@lru_cache(maxsize=256)
def inverse_basis(size, position,qindex=QINDEX):
    coeff = [0] * min(size,32)**2
    coeff[position] = 32
    prediction = [128] * (size * size)
    result = inverse_block(size, coeff, prediction, 0,qindex)
    basis = tuple(value - 128 for value in result["recon"])
    need(any(basis), "zero inverse basis for selected AC position")
    return basis


def select_dc(src, dst, width, x, y, size, native=None,visible_height=None):
    sides = []
    if y:
        sides.extend(dst[(y - 1) * width + x:(y - 1) * width + x + size])
    if x:
        sides.extend(dst[(min(y+j,visible_height-1) if visible_height is not None else y+j) * width + x - 1] for j in range(size))
    prediction = (sum(sides) + len(sides) // 2) // len(sides) if sides else 128
    samples = [
        value
        for row in range(size)
        for value in src[(y + row) * width + x:(y + row) * width + x + size]
    ]
    if native is not None:
        return native.select_dc(size,samples,prediction),prediction,samples
    total = sum(samples)
    squares = sum(value * value for value in samples)
    count = size * size
    best = None
    for q, residual in dc.LEVELS[size]:
        if abs(q) > DC_ABS_MAX:
            continue
        reconstructed = dc.clip(prediction + residual, 0, 255)
        sse = squares - 2 * reconstructed * total + count * reconstructed * reconstructed
        key = (sse, abs(q), q)
        if best is None or key < best[0]:
            best = (key, q)
    need(best is not None, "no bounded DC candidate")
    return best[1], prediction, samples


def encode_block(src, dst, width, x, y, size, ordinal, rate_context, native=None,visible_height=None):
    qindex=getattr(native,"qindex",QINDEX)
    rd_lambda=getattr(native,"rd_lambda",RD_LAMBDA)
    dc_q, prediction_value, samples = select_dc(src, dst, width, x, y, size, native,visible_height)
    prediction = [prediction_value] * (size * size)
    coeff = [0] * 1024
    coeff[0] = dc_q

    def descriptor(vector):
        return dict(size=size,qindex=qindex,ordinal=ordinal,coeff=vector,prediction=prediction)
    dc_result = (inverse_block(size, coeff, prediction, ordinal) if native is None
                 else native.candidates([descriptor(coeff)])[0])
    need(dc_result["status"]=="OK", "DC inverse failed")
    dc_recon = dc_result["recon"]
    need(dc_recon == [dc.clip(prediction_value + dc.dc(dc_q,size,qindex),0,255)]*(size*size), "E02 DC parity")
    def error(recon):
        return (sum((a-b)**2 for a,b in zip(samples,recon)) if native is None
                else native.sse(size,samples,recon))
    dc_sse = error(dc_recon)

    # Deterministic matched-basis forward analysis: each basis is generated by
    # the exact accepted E01 inverse at q=32, then projected against the source
    # residual. This proposes coefficients; the final candidate is always
    # reconstructed by the exact inverse before it can be emitted.
    if native is not None:
        coeff = native.project_coeff(size,samples,dc_recon,dc_q)
        validate_coeff(coeff)
    else:
        residual = [samples[i] - dc_recon[i] for i in range(len(samples))]
        for position in SCAN[1:]:
            basis = inverse_basis(size, position)
            norm = sum(value * value for value in basis)
            dot = sum(residual[i] * basis[i] for i in range(len(residual)))
            q = dc.clip(round_ratio(32 * dot, norm), -AC_ABS_MAX, AC_ABS_MAX)
            if q:
                coeff[position] = q
                for i, value in enumerate(basis):
                    residual[i] -= round_ratio(q * value, 32)

    # Compare DC, a truncated prefix and the full proposal. Estimate TXB
    # rate from the same static CDF rows and the actual preceding contexts,
    # using private copies so rejected candidates cannot mutate state.
    dc_coeff = [0] * 1024
    dc_coeff[0] = dc_q
    short_coeff = [0] * 1024
    for position in SCAN[:5]:
        short_coeff[position] = coeff[position]
    candidates = []
    rejected_mixed = 0
    seen = set()
    vectors=[]
    for vector in (dc_coeff, short_coeff, coeff):
        key = tuple(vector)
        if key in seen:
            continue
        seen.add(key)
        vectors.append(vector)
    mixed = vectors[1:]
    if native is not None and mixed:
        results = native.candidates([descriptor(v) for v in mixed])
        need(len(results)==len(mixed), "native candidate count")
        for result in results:
            need(result["ordinal"]==ordinal and result["status"] in ("OK","NONCONFORMING_ARITHMETIC"), "native candidate identity/status")
        results = [None if r["status"]=="NONCONFORMING_ARITHMETIC" else r for r in results]
    else:
        results = [try_inverse(size,v,prediction,ordinal) for v in mixed]
    for vector,result in zip(vectors,[dc_result]+results):
        key=tuple(vector)
        if result is None:
            rejected_mixed += 1
            continue
        sse = error(result["recon"])
        if sse > dc_sse:
            continue
        bits = estimate_txb_bits(vector, *rate_context)
        candidates.append((sse + rd_lambda * bits, bits, sse, key, result))
    _, estimated_bits, candidate_sse, vector, candidate = min(candidates, key=lambda v: v[:4])
    coeff = list(vector)
    ac_improved = candidate_sse < dc_sse

    validate_coeff(coeff)
    recon = candidate["recon"]
    for row in range(size):
        dst[(y + row) * width + x:(y + row) * width + x + size] = bytes(
            recon[row * size:(row + 1) * size]
        )

    nonzero = [[position, coeff[position]] for position in SCAN if coeff[position] != 0]
    eob = max((ordinal_in_scan + 1 for ordinal_in_scan, position in enumerate(SCAN)
               if coeff[position] != 0), default=0)
    return {
        "coeff": coeff,
        "prediction": prediction_value,
        "dc_q": dc_q,
        "nonzero": nonzero,
        "eob": eob,
        "sse_dc": dc_sse,
        "estimated_txb_bits": estimated_bits,
        "rejected_mixed": rejected_mixed,
        "sse": candidate_sse,
        "ac_improved": ac_improved and eob > 1,
        "recon": recon,
    }


def coeff_base_context(tx_size, position, quant, offset_override=None):
    stride=min(tx_size,32);row,col=divmod(position,stride)
    offsets = CDF["dct_dct_context"]["sig_ref_diff_offset_2d"]
    magnitude = 0
    for dy, dx in offsets:
        rr, cc = row + dy, col + dx
        if 0 <= rr < stride and 0 <= cc < stride:
            magnitude += min(abs(quant[rr * stride + cc]), 3)
    context = min((magnitude + 1) >> 1, 4)
    if row == 0 and col == 0:
        return 0
    key = "coeff_base_ctx_offset_tx64" if tx_size == 64 else "coeff_base_ctx_offset_tx32"
    offset = CDF["dct_dct_context"][key] if offset_override is None else offset_override
    return context + offset[min(row, 4)][min(col, 4)]


def coeff_br_context(position, quant):
    stride=16 if len(quant)==256 else 32;row,col=divmod(position,stride)
    magnitude = 0
    for dy, dx in CDF["dct_dct_context"]["mag_ref_offset_2d"]:
        rr, cc = row + dy, col + dx
        if 0 <= rr < stride and 0 <= cc < stride:
            magnitude += min(quant[rr * stride + cc], 15)
    magnitude = min((magnitude + 1) >> 1, 6)
    if position == 0:
        return magnitude
    if row < 2 and col < 2:
        return magnitude + 7
    return magnitude + 14


def txb_skip_context(plane, x, above_level, left_level, above_dc, left_dc):
    if plane == 0:
        return 0
    above = above_level[plane][x] != 0 or above_dc[plane][x] != 0
    left = left_level[plane] != 0 or left_dc[plane] != 0
    return 7 + int(above) + int(left)


def dc_sign_context(plane, x, above_dc, left_dc,visible_h4=None):
    width4 = 16 if plane == 0 else 8
    height4 = (16 if plane == 0 else 8) if visible_h4 is None else visible_h4
    above = above_dc[plane][x]
    left = left_dc[plane]
    score = width4 * (1 if above == 2 else -1 if above == 1 else 0)
    score += height4 * (1 if left == 2 else -1 if left == 1 else 0)
    return 1 if score < 0 else 2 if score > 0 else 0


def append_symbol(rows, field, symbol, cdf, frame, x, y, plane=-1,
                  context=0, scan_ordinal=-1, position=-1, level=-1):
    need(0 <= int(symbol) < len(cdf), f"{field} symbol {symbol} outside CDF alphabet {len(cdf)}")
    need(cdf and cdf[-1] == 32768, f"{field} CDF missing terminal 32768")
    rows.append((
        {
            "frame": frame,
            "x": x,
            "y": y,
            "plane": plane,
            "field": field,
            "symbol": int(symbol),
            "context": int(context),
            "scan_ordinal": int(scan_ordinal),
            "position": int(position),
            "level": int(level),
        },
        cdf,
    ))


def encode_txb(coeff, plane, x, y, frame, above_level, left_level, above_dc, left_dc, rows,visible_h4=None,profile=None):
    ptype = 0 if plane == 0 else 1
    tx_size = (64 if plane == 0 else 32) if profile is None else profile["size"]
    validate_coeff(coeff,tx_size)
    scan=scan_for(tx_size)
    tx_context = tx_size.bit_length()-3
    all_zero = not any(coeff)
    skip_ctx = txb_skip_context(plane, x, above_level, left_level, above_dc, left_dc)
    if plane == 0:
        skip_cdf = CDF["txb_skip"]["y_ctx0"]
    else:
        skip_cdf = CDF["txb_skip"][f"uv_ctx{skip_ctx}"]
    if profile is not None:skip_ctx,skip_cdf=profile["skip_ctx"],profile["skip_cdf"]
    append_symbol(rows, "all_zero", int(all_zero), skip_cdf, frame, x, y,
                  plane, skip_ctx)
    if all_zero:
        above_level[plane][x] = 0
        left_level[plane] = 0
        above_dc[plane][x] = 0
        left_dc[plane] = 0
        return {"eob": 0, "cul_level": 0, "dc_category": 0, "txb_skip_context": skip_ctx}

    if profile is not None and "tx_type_cdf" in profile:
        append_symbol(rows,"inter_tx_type",1,profile["tx_type_cdf"],frame,x,y,plane,3)
    eob = max((i + 1 for i, position in enumerate(scan) if coeff[position] != 0), default=0)
    need(1 <= eob <= 16, "EOB outside bounded prefix")
    eob_pt = eob if eob < 2 else (eob - 1).bit_length() + 1
    append_symbol(rows, "eob_pt_256" if tx_size==16 else "eob_pt_1024", eob_pt - 1, profile["eob"] if profile is not None else CDF["eob_pt_1024"][str(ptype)],
                  frame, x, y, plane, eob_pt - 1)

    eob_base = eob_pt if eob_pt < 2 else (1 << (eob_pt - 2)) + 1
    eob_shift = max(-1, eob_pt - 3)
    if eob_shift >= 0:
        remainder = eob - eob_base
        extra_symbol = (remainder >> eob_shift) & 1
        extra_context = eob_pt - 3
        extra_cdf = profile["extra"][str(extra_context)] if profile is not None else CDF["eob_extra"][str(tx_context)][str(ptype)][str(extra_context)]
        append_symbol(rows, "eob_extra", extra_symbol, extra_cdf,
                      frame, x, y, plane, extra_context)
        for i in range(1, max(0, eob_pt - 2)):
            shift = max(0, eob_pt - 2) - 1 - i
            bit = (remainder >> shift) & 1
            append_symbol(rows, "eob_extra_bit", bit, UNIFORM,
                          frame, x, y, plane, shift)

    # AV1 coefficient magnitude pass is reverse scan order. Quant contains
    # only the base/BR level at this stage, including the capped pre-Golomb
    # value used by later coefficient contexts.
    quant = [0] * len(coeff)
    for scan_ordinal in range(eob - 1, -1, -1):
        position = scan[scan_ordinal]
        magnitude = abs(coeff[position])
        if scan_ordinal == eob - 1:
            eob_context = 0 if scan_ordinal == 0 else 1 if scan_ordinal <= len(coeff)//8 else 2 if scan_ordinal <= len(coeff)//4 else 3
            symbol = min(magnitude, 3) - 1
            cdf = profile["base_eob"][str(eob_context)] if profile is not None else CDF["coeff_base_eob"][str(tx_context)][str(ptype)][str(eob_context)]
            append_symbol(rows, "coeff_base_eob", symbol, cdf, frame, x, y,
                          plane, eob_context, scan_ordinal, position, magnitude)
            level = symbol + 1
        else:
            context = coeff_base_context(tx_size, position, quant,profile.get("offset") if profile is not None else None)
            symbol = min(magnitude, 3)
            cdf = profile["base"][str(context)] if profile is not None else CDF["coeff_base"][str(tx_context)][str(ptype)][str(context)]
            append_symbol(rows, "coeff_base", symbol, cdf, frame, x, y,
                          plane, context, scan_ordinal, position, magnitude)
            level = symbol

        if level > 2:
            for _ in range(4):
                context = coeff_br_context(position, quant)
                br_symbol = min(max(magnitude - level, 0), 3)
                cdf = profile["br"][str(context)] if profile is not None else CDF["coeff_br"][str(ptype)][str(context)]
                append_symbol(rows, "coeff_br", br_symbol, cdf, frame, x, y,
                              plane, context, scan_ordinal, position, level)
                level += br_symbol
                if br_symbol < 3:
                    break
        quant[position] = level

    # Signs and any Golomb suffix are decoded in forward scan order.
    cul_level = 0
    dc_category = 0
    for scan_ordinal in range(eob):
        position = scan[scan_ordinal]
        level = quant[position]
        q = coeff[position]
        if level:
            sign = int(q < 0)
            if scan_ordinal == 0:
                context = profile["sign_ctx"] if profile is not None else dc_sign_context(plane, x, above_dc, left_dc,visible_h4)
                cdf = CDF["dc_sign"][str(ptype)][str(context)]
                append_symbol(rows, "dc_sign", sign, cdf, frame, x, y,
                              plane, context, scan_ordinal, position, level)
            else:
                append_symbol(rows, "sign_bit", sign, UNIFORM, frame, x, y,
                              plane, 0, scan_ordinal, position, level)

            if level > 14:
                golomb_value = abs(q) - 14
                need(golomb_value >= 1, "Golomb value")
                bits = bin(golomb_value)[2:]
                for _ in range(len(bits) - 1):
                    append_symbol(rows, "golomb_length_bit", 0, UNIFORM,
                                  frame, x, y, plane, 0, scan_ordinal, position, level)
                append_symbol(rows, "golomb_length_bit", 1, UNIFORM,
                              frame, x, y, plane, 0, scan_ordinal, position, level)
                for bit in bits[1:]:
                    append_symbol(rows, "golomb_data_bit", int(bit), UNIFORM,
                                  frame, x, y, plane, 0, scan_ordinal, position, level)
                level = golomb_value + 14

            quant[position] = -level if sign else level
            cul_level += level
            if position == 0:
                dc_category = 1 if sign else 2
        else:
            quant[position] = 0

    cul_level = min(63, cul_level)
    # Every admitted transform spans the full plane block, so all 4x4
    # cells along each edge carry the same context value. Store that value
    # once per superblock column/row.
    above_level[plane][x] = cul_level
    above_dc[plane][x] = dc_category
    left_level[plane] = cul_level
    left_dc[plane] = dc_category
    return {
        "eob": eob,
        "cul_level": cul_level,
        "dc_category": dc_category,
        "txb_skip_context": skip_ctx,
    }


def estimate_txb_bits(coeff, plane, bx, by, frame, above_level, left_level, above_dc, left_dc,visible_h4=None):
    rows = []
    encode_txb(coeff, plane, bx, by, frame,
               [r[:] for r in above_level], left_level[:],
               [r[:] for r in above_dc], left_dc[:], rows,visible_h4)
    # Static CDF estimate, not actual arithmetic-coded bytes; excludes
    # shared block headers/skip. Whole-stream evaluation uses actual bytes.
    return sum(-math.log2((cdf[row["symbol"]] -
                 (cdf[row["symbol"]-1] if row["symbol"] else 0))/32768.0)
               for row,cdf in rows)


def entropy(rows,geometry=(192,256),motion=False,partition=False,partition_inter=False,partition_motion=False,tx_select=False,restoration=None,intra_tx=False):
    need(geometry in ((192,256),(640,384),(1920,1088)), "entropy geometry")
    symbol_cap,tile_cap=((52680,85607) if motion else (51780,84145)) if geometry==(640,384) else (MAX_SYMBOLS_PER_FRAME,MAX_TILE_BYTES)
    if geometry==(1920,1088):
        symbol_cap=510*(878 if motion else 863);tile_cap=(15+13*symbol_cap+7)//8
    if partition:
        from restoration_wire import symbol_budget
        # At most four leaves per SB, each with three sparse TXBs.
        symbol_cap=(geometry[0]//64)*(geometry[1]//64)*4*(901 if partition_motion else 869 if partition_inter else 864)+geometry[0]//64*(geometry[1]//64)*(1+(3500 if tx_select==2 else 5*int(tx_select))+symbol_budget(restoration)+4*int(intra_tx))
        tile_cap=(15+13*symbol_cap+7)//8
    need(len(rows) <= symbol_cap, "symbol cap")
    lo, rng, loaded = 0, 32768, 15
    for row, cdf in rows:
        symbol = row["symbol"]
        lower = prior.cutoff(rng, cdf, symbol)
        width = prior.cutoff(rng, cdf, symbol - 1) - lower
        need(width > 0, "empty arithmetic interval")
        renorm = 16 - width.bit_length()
        lo = (lo + lower) << renorm
        rng = width << renorm
        loaded += renorm
        row.update(renorm=renorm, range=rng, loaded_bits=loaded)
    representative = lo + (16383 - lo) % 32768
    need(representative < lo + rng and representative < (1 << loaded), "representative")
    raw = ((1 << loaded) - 1) ^ representative
    data = (raw << ((-loaded) % 8)).to_bytes((loaded + 7) // 8, "big")
    need(2 <= len(data) <= tile_cap, "tile payload cap")

    stream = int.from_bytes(data, "big")
    total = len(data) * 8
    position = 15
    rng = 32768
    value = 32767 ^ (stream >> (total - 15))
    for row, cdf in rows:
        symbol = next(i for i in range(len(cdf))
                      if value >= prior.cutoff(rng, cdf, i))
        need(symbol == row["symbol"], "arithmetic replay symbol")
        lower = prior.cutoff(rng, cdf, symbol)
        rng = prior.cutoff(rng, cdf, symbol - 1) - lower
        value -= lower
        renorm = 16 - rng.bit_length()
        rng <<= renorm
        need(position + renorm <= total, "arithmetic read bounds")
        new_bits = (stream >> (total - position - renorm)) & ((1 << renorm) - 1)
        position += renorm
        value = new_bits ^ (((value + 1) << renorm) - 1)
        need(0 <= value < rng, "arithmetic replay interval")
        need(rng == row["range"] and position == row["loaded_bits"], "arithmetic replay state")
        row["replay_value"] = value
    end_position = position - 15
    need(stream & ((1 << (total - end_position)) - 1) == 1 << (total - end_position - 1),
         "arithmetic termination")
    return prior.obu(4, data), {
        "symbols": [row for row, _ in rows],
        "payload_bytes": len(data),
        "loaded_bits": position,
        "final_range": rng,
        "symbol_max_bits": total - position,
        "trailing_bit_position": end_position,
    }


def encode_frame(raw, frame_index, native=None, geometry=(192,256),visible_height=None,directional=None):
    need(geometry in ((192,256),(640,384),(1920,1088)), "key geometry")
    w,h=geometry;cols,rows_count=w//64,h//64
    need(visible_height is None or (geometry==(1920,1088) and visible_height==1080),"visible height")
    need(type(raw) is bytes and len(raw)==w*h*3//2, "key frame size")
    y_size = w * h
    c_size = y_size // 4
    src = [raw[:y_size], raw[y_size:y_size + c_size], raw[y_size + c_size:]]
    out = [bytearray(len(plane)) for plane in src]
    above_level = [[0] * cols for _ in range(3)]
    above_dc = [[0] * cols for _ in range(3)]
    above_skip = [0] * cols
    above_mode = [0] * cols
    if directional is not None:
        import intra_modes as im
        need(native is not None,"directional native backend")
    rows = []
    blocks = []

    for by in range(rows_count):
        # Left contexts are row-local; above contexts survive to the next SB row.
        left_level = [0] * 3
        left_dc = [0] * 3
        left_skip = 0
        left_mode = 0
        for bx in range(cols):
            plane_blocks = []
            for plane in range(3):
                size = 64 if plane == 0 else 32
                width = w if plane == 0 else w // 2
                x = bx * size
                y = by * size
                ordinal = frame_index * (cols*rows_count*3) + (by * cols + bx) * 3 + plane
                vh=(visible_height if plane==0 else visible_height//2) if visible_height is not None else None
                h4=min(size,vh-y)//4 if vh is not None else None
                plane_blocks.append(encode_block(src[plane], out[plane], width,
                                                  x, y, size, ordinal,
                                                  (plane,bx,by,frame_index,above_level,left_level,above_dc,left_dc,h4),native,vh))

            skip_context = above_skip[bx] + left_skip
            y_mode=0
            if directional is not None:
                # The original DC path is an exact candidate. Chroma stays DC.
                # Compare actual context-dependent mode/skip/coeff signal rates;
                # candidates are local and never change neighbouring pixels.
                base=plane_blocks[0];x=bx*64;y=by*64
                samples=[v for j in range(64) for v in src[0][(y+j)*w+x:(y+j)*w+x+64]]
                h4=min(64,visible_height-y)//4 if visible_height is not None else None
                uv_zero=not any(any(b["coeff"]) for b in plane_blocks[1:])
                uv_bits=sum(b["estimated_txb_bits"] for b in plane_blocks[1:])
                def cost(mode,c,bits):
                    skip=int(uv_zero and not any(c["coeff"]))
                    signals=im.symbols(mode,above_mode[bx],left_mode)
                    def rate(cdf,s):return -math.log2((cdf[s]-(cdf[s-1] if s else 0))/32768.0)
                    rate_bits=rate(prior.SKIP[skip_context],skip)+sum(rate(cdf,s) for _,s,cdf in signals)
                    if not skip:rate_bits+=uv_bits+bits
                    return (c["sse"]+getattr(native,"rd_lambda",RD_LAMBDA)*rate_bits,rate_bits,c["sse"],mode,tuple(c["coeff"][p] for p in sorted(SCAN)))
                best=(cost(0,base,base["estimated_txb_bits"]),0,base)
                for mode,avail in ((1,by>0),(2,bx>0)):
                    if not avail:continue
                    pred=im.predict(out[0],w,x,y,mode,visible_height)
                    for c in directional.plane_candidates(native,samples,pred,64,0,bx,by,frame_index,
                            above_level,left_level,above_dc,left_dc,geometry,h4):
                        key=cost(mode,c,c["bits"])
                        if key<best[0]:
                            v=c["coeff"];eob=max((i+1 for i,p in enumerate(SCAN) if v[p]),default=0)
                            best=(key,mode,dict(coeff=v,prediction=sha(bytes(pred)),dc_q=c["dc_q"],
                                nonzero=[[p,v[p]] for p in SCAN if v[p]],eob=eob,sse_dc=c["sse_dc"],
                                estimated_txb_bits=c["bits"],rejected_mixed=0,sse=c["sse"],
                                ac_improved=c["sse"]<c["sse_dc"] and eob>1,recon=c["recon"]))
                _,y_mode,plane_blocks[0]=best
                if y_mode:
                    for j in range(64):
                        out[0][(y+j)*w+x:(y+j)*w+x+64]=bytes(plane_blocks[0]["recon"][j*64:(j+1)*64])
            block_skip = int(not any(any(block["coeff"]) for block in plane_blocks))

            def add(field, symbol, cdf, context=0):
                append_symbol(rows, field, symbol, cdf, frame_index, bx, by,
                              -1, context)

            add("partition", 0, prior.PART)
            add("skip", block_skip, prior.SKIP[skip_context], skip_context)
            if directional is None:
                add("y_mode", 0, prior.Y)
                add("uv_mode", 0, prior.UV)
            else:
                for field,value,cdf in im.symbols(y_mode,above_mode[bx],left_mode):add(field,value,cdf)
            above_mode[bx]=left_mode=y_mode
            above_skip[bx] = left_skip = block_skip

            txb_reports = []
            if block_skip:
                for plane in range(3):
                    above_level[plane][bx] = 0
                    left_level[plane] = 0
                    above_dc[plane][bx] = 0
                    left_dc[plane] = 0
            else:
                for plane, block in enumerate(plane_blocks):
                    txb = encode_txb(block["coeff"], plane, bx, by, frame_index,
                                     above_level, left_level, above_dc, left_dc, rows,
                                     min(64 if plane==0 else 32,(visible_height if plane==0 else visible_height//2)-by*(64 if plane==0 else 32))//4 if visible_height is not None else None)
                    txb_reports.append({"plane": plane, **txb})
            blocks.append({
                "x": bx,
                "y": by,
                **({"y_mode":y_mode} if directional is not None else {}),
                "skip": block_skip,
                "skip_context": skip_context,
                "planes": [
                    {
                        "plane": plane,
                        "size": 64 if plane == 0 else 32,
                        "dc_q": block["dc_q"],
                        "prediction": block["prediction"],
                        "nonzero": block["nonzero"],
                        "eob": block["eob"],
                        "sse_dc": block["sse_dc"],
                        "sse": block["sse"],
                        "estimated_txb_bits": block["estimated_txb_bits"],
                        "rejected_mixed": block["rejected_mixed"],
                        "ac_improved": block["ac_improved"],
                    }
                    for plane, block in enumerate(plane_blocks)
                ],
                "txb": txb_reports,
            })

    tile, tile_ledger = entropy(rows,geometry)
    reconstructed = b"".join(out)
    total_sse = sum(
        plane["sse"]
        for block in blocks
        for plane in block["planes"]
    )
    dc_sse = sum(
        plane["sse_dc"]
        for block in blocks
        for plane in block["planes"]
    )
    ac_blocks = sum(
        1 for block in blocks for plane in block["planes"] if plane["ac_improved"]
    )
    return tile, reconstructed, {
        "frame_index": frame_index,
        "blocks": blocks,
        "tile": tile_ledger,
        "sse_dc_control": dc_sse,
        "sse_ac_candidate": total_sse,
        "ac_improved_blocks": ac_blocks,
        "cdf_table_sha256": CDF_SHA256,
    }


def level_envelope(packets, tile_sizes):
    frame_count = len(packets)
    picture_samples = W * H
    fps = 30
    display_rate = picture_samples * fps
    decode_rate = 5529600
    packet_bits = [len(packet) * 8 for packet in packets]
    total_bits = sum(packet_bits)
    average_bitrate = total_bits * fps / frame_count
    peak_frame_bitrate = max(packet_bits) * fps
    peak_buffer_bits = total_bits
    max_tile = max(tile_sizes)
    max_frame = max(len(packet) for packet in packets)

    need(picture_samples <= 147456, "AV1 level 2.0 MaxPicSize")
    need(display_rate <= 4423680, "AV1 level 2.0 MaxDisplayRate")
    need(decode_rate <= 5529600, "AV1 level 2.0 MaxDecodeRate")
    need(average_bitrate <= MAX_BITRATE, "AV1 level 2.0 bitrate envelope")
    need(peak_frame_bitrate <= MAX_BITRATE, "project peak-frame bitrate cap")
    need(peak_buffer_bits <= MAX_CPB_BITS, "project sequence-window buffer cap")
    need(max_tile <= MAX_TILE_BYTES, "project tile byte cap")
    need(max_frame <= MAX_FRAME_BYTES, "project frame byte cap")

    raw_bytes = FRAME * frame_count
    total_bytes = sum(len(packet) for packet in packets)
    return {
        "level": "2.0",
        "picture_samples": picture_samples,
        "max_picture_samples": 147456,
        "display_rate": display_rate,
        "max_display_rate": 4423680,
        "decode_rate": decode_rate,
        "max_decode_rate": 5529600,
        "average_bitrate_bps": average_bitrate,
        "peak_frame_bitrate_bps": peak_frame_bitrate,
        "max_bitrate_bps": MAX_BITRATE,
        "sequence_window_bits": peak_buffer_bits,
        "max_cpb_bits": MAX_CPB_BITS,
        "max_tile_payload_bytes": max_tile,
        "max_frame_packet_bytes": max_frame,
        "project_tile_cap_bytes": MAX_TILE_BYTES,
        "project_frame_cap_bytes": MAX_FRAME_BYTES,
        "raw_input_bytes": raw_bytes,
        "bitstream_bytes": total_bytes,
        "raw_to_bitstream_ratio": raw_bytes / total_bytes if total_bytes else None,
        "decoder_model_signaled": False,
        "note": "Level/profile envelope plus conservative project caps; no decoder model timing is signaled.",
    }


def encode(raw):
    if type(raw) is not bytes or len(raw) > MAX_RAW or len(raw) % FRAME:
        raise prior.InvalidInput("unsupported raw input length")
    frame_count = len(raw) // FRAME
    if not 2 <= frame_count <= 4:
        raise prior.InvalidInput("F01 supports 2..4 frames")
    sequence, sequence_ledger = prior.seq()
    frame_header, frame_header_ledger = prior.header()
    packets = []
    reconstructions = []
    frames = []
    tile_sizes = []

    for frame_index in range(frame_count):
        start = frame_index * FRAME
        tile, recon, ledger = encode_frame(raw[start:start + FRAME], frame_index)
        tile_sizes.append(ledger["tile"]["payload_bytes"])
        packet = prior.obu(2, b"") + (sequence if frame_index == 0 else b"") + frame_header + tile
        packets.append(packet)
        reconstructions.append(recon)
        frames.append(ledger)

    level = level_envelope(packets, tile_sizes)
    level["e02_timing_model"] = dc.timing(packets, [len(frame_header)+len(prior.obu(4,bytes(n))) for n in tile_sizes])
    # Reused bounded project timing assumptions; not independent Annex E proof.
    ivf = struct.pack("<4sHH4sHHIIII", b"DKIF", 0, 32, b"AV01",
                      W, H, 30, 1, frame_count, 0)
    for frame_index, packet in enumerate(packets):
        ivf += struct.pack("<IQ", len(packet), frame_index) + packet
    reconstructed = b"".join(reconstructions)
    need(len(ivf) <= MAX_OUTPUT and len(reconstructed) <= MAX_RAW, "output cap")
    return ivf, reconstructed, {
        "profile": {
            "width": W,
            "height": H,
            "bit_depth": 8,
            "chroma": "4:2:0",
            "frames": frame_count,
            "fps": 30,
            "qindex": QINDEX,
            "transform": "DCT_DCT",
            "eob_max": 16,
            "abs_dc_max": DC_ABS_MAX,
            "abs_ac_max": AC_ABS_MAX,
        },
        "sequence": sequence_ledger,
        "frame_header": frame_header_ledger,
        "frames": frames,
        "level": level,
        "input_sha256": sha(raw),
        "ivf_sha256": sha(ivf),
        "recon_sha256": sha(reconstructed),
        "cdf_table_sha256": CDF_SHA256,
    }


def main():
    try:
        raw = sys.stdin.buffer.read(MAX_RAW + 1)
        if len(raw) > MAX_RAW:
            raise prior.InvalidInput("raw input cap")
        ivf, recon, ledger = encode(raw)
        output = json.dumps({
            "admission": "ACCEPTED",
            "ivf": base64.b64encode(ivf).decode("ascii"),
            "recon": base64.b64encode(recon).decode("ascii"),
            "ledger": ledger,
        }, separators=(",", ":"), allow_nan=False)
        need(len(output) <= MAX_OUTPUT, "JSON output cap")
    except prior.InvalidInput as exc:
        print(json.dumps({"admission": "INVALID_REQUEST", "reason": str(exc)}), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({
            "process_failure": str(exc),
            "primary_type": type(exc).__name__,
        }), file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
