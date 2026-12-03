#!/usr/bin/env python3
"""Extract the exact default CDF rows used by the admitted G06-F F01 profile."""
import argparse
import hashlib
import json
import re
from pathlib import Path

SPEC_COMMIT = "4f2ff41559ab4ac241d1957a17e1f1c2814e26d2"
SPEC_BLOBS = {
    "10.additional.tables.md": "003e53502daa0baef67a35173f0999f428a42c20",
    "09.parsing.process.md": "fc8b5bc9cec5983bdea05666795002a843130541",
}
QCTX = 3
Y_TX_CTX = 4
UV_TX_CTX = 3
BR_TX_CTX = 3
SCAN_PREFIX_16 = [0, 1, 32, 64, 33, 2, 3, 34, 65, 96, 128, 97, 66, 35, 4, 5]


def git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def parse_c_array(text: str, name: str):
    match = re.search(r"(?m)^" + re.escape(name) + r"\s*(.*?)=\s*\{", text)
    if not match:
        raise ValueError(f"missing table {name}")
    start = match.end() - 1
    depth = 0
    for end in range(start, len(text)):
        if text[end] == "{":
            depth += 1
        elif text[end] == "}":
            depth -= 1
            if depth == 0:
                break
    else:
        raise ValueError(f"unterminated table {name}")
    body = re.sub(r"//[^\n]*|/\*.*?\*/", "", text[start:end + 1], flags=re.S)
    tokens = re.findall(r"\{|\}|-?\d+|\*|,", body)
    pos = 0

    def value():
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError(f"truncated table {name}")
        if tokens[pos] == "{":
            pos += 1
            out = []
            while pos < len(tokens) and tokens[pos] != "}":
                if tokens[pos] == ",":
                    pos += 1
                    continue
                out.append(value())
            if pos >= len(tokens):
                raise ValueError(f"unclosed nested array {name}")
            pos += 1
            return out
        number = int(tokens[pos])
        pos += 1
        if pos < len(tokens) and tokens[pos] == "*":
            pos += 1
            number *= int(tokens[pos])
            pos += 1
        return number

    return value()


def shape(value):
    if not isinstance(value, list):
        return []
    return [len(value)] + (shape(value[0]) if value else [])


def cdf(row):
    if len(row) < 2 or row[-2:] != [32768, 0]:
        raise ValueError(f"unexpected AV1 CDF sentinel: {row[-3:]}")
    return row[:-1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    raw = {name: (args.spec_dir / name).read_bytes() for name in SPEC_BLOBS}
    for name, expected in SPEC_BLOBS.items():
        actual = git_blob_sha1(raw[name])
        if actual != expected:
            raise SystemExit(f"pinned AV1 spec blob mismatch: {name}: {actual} != {expected}")
    text = {name: raw[name].decode("utf-8") for name in SPEC_BLOBS}
    tables = text["10.additional.tables.md"]
    parsing = text["09.parsing.process.md"]

    skip = parse_c_array(tables, "Default_Txb_Skip_Cdf")
    eob = parse_c_array(tables, "Default_Eob_Pt_1024_Cdf")
    extra = parse_c_array(tables, "Default_Eob_Extra_Cdf")
    dc_sign = parse_c_array(tables, "Default_Dc_Sign_Cdf")
    base_eob = parse_c_array(tables, "Default_Coeff_Base_Eob_Cdf")
    base = parse_c_array(tables, "Default_Coeff_Base_Cdf")
    br = parse_c_array(tables, "Default_Coeff_Br_Cdf")

    coeff_offset = parse_c_array(parsing, "Coeff_Base_Ctx_Offset")
    mag_offset = parse_c_array(parsing, "Mag_Ref_Offset_With_Tx_Class")
    sig_offset = parse_c_array(tables, "Sig_Ref_Diff_Offset")

    expected_shapes = {
        "txb_skip": [4, 5, 13, 3],
        "eob_pt_1024": [4, 2, 12],
        "eob_extra": [4, 5, 2, 9, 3],
        "dc_sign": [4, 2, 3, 3],
        "coeff_base_eob": [4, 5, 2, 4, 4],
        "coeff_base": [4, 5, 2, 42, 5],
        "coeff_br": [4, 5, 2, 21, 5],
    }
    for name, value in [
        ("txb_skip", skip), ("eob_pt_1024", eob), ("eob_extra", extra),
        ("dc_sign", dc_sign), ("coeff_base_eob", base_eob),
        ("coeff_base", base), ("coeff_br", br),
    ]:
        if shape(value) != expected_shapes[name]:
            raise SystemExit(f"{name} shape mismatch: {shape(value)}")

    result = {
        "schema": "gpu-av1-g06f-f01-cdf-v1",
        "spec_commit": SPEC_COMMIT,
        "spec_blob_sha1": SPEC_BLOBS,
        "qindex": 128,
        "coeff_cdf_q_ctx": QCTX,
        "tx_size_context": {
            "TX_64X64": Y_TX_CTX,
            "TX_32X32": UV_TX_CTX,
            "coeff_br_min_tx_size": BR_TX_CTX,
        },
        "scan_prefix_16": SCAN_PREFIX_16,
        "txb_skip": {
            "y_ctx0": cdf(skip[QCTX][Y_TX_CTX][0]),
            "uv_ctx7": cdf(skip[QCTX][UV_TX_CTX][7]),
            "uv_ctx8": cdf(skip[QCTX][UV_TX_CTX][8]),
            "uv_ctx9": cdf(skip[QCTX][UV_TX_CTX][9]),
        },
        "eob_pt_1024": {str(plane): cdf(eob[QCTX][plane]) for plane in range(2)},
        "eob_extra": {
            str(tx): {
                str(plane): {
                    str(ctx): cdf(extra[QCTX][tx][plane][ctx])
                    for ctx in (0, 1, 2)
                }
                for plane in range(2)
            }
            for tx in (UV_TX_CTX, Y_TX_CTX)
        },
        "dc_sign": {
            str(plane): {
                str(ctx): cdf(dc_sign[QCTX][plane][ctx])
                for ctx in range(3)
            }
            for plane in range(2)
        },
        "coeff_base_eob": {
            str(tx): {
                str(plane): {
                    str(ctx): cdf(base_eob[QCTX][tx][plane][ctx])
                    for ctx in range(4)
                }
                for plane in range(2)
            }
            for tx in (UV_TX_CTX, Y_TX_CTX)
        },
        "coeff_base": {
            str(tx): {
                str(plane): {
                    str(ctx): cdf(base[QCTX][tx][plane][ctx])
                    for ctx in range(42)
                }
                for plane in range(2)
            }
            for tx in (UV_TX_CTX, Y_TX_CTX)
        },
        "coeff_br": {
            str(plane): {
                str(ctx): cdf(br[QCTX][BR_TX_CTX][plane][ctx])
                for ctx in range(21)
            }
            for plane in range(2)
        },
        "dct_dct_context": {
            "sig_ref_diff_offset_2d": sig_offset[0],
            "mag_ref_offset_2d": mag_offset[0],
            "coeff_base_ctx_offset_tx32": coeff_offset[3],
            "coeff_base_ctx_offset_tx64": coeff_offset[4],
        },
        "encoder_domain": {
            "eob_max": 16,
            "scan_ordinals": [0, 15],
            "abs_q_max": 63,
            "outside_prefix_nonzero": False,
        },
    }

    # Pin q-context and transform-context selection against accepted E02 CDF rows.
    assert result["txb_skip"]["y_ctx0"] == [31539, 32768]
    assert [result["txb_skip"][f"uv_ctx{i}"][0] for i in (7, 8, 9)] == [4656, 16074, 24704]
    assert result["eob_pt_1024"]["0"] == [
        6698, 8334, 11961, 15762, 20186, 23862, 27434, 29326, 31082, 32050, 32768
    ]
    assert result["coeff_base_eob"]["4"]["0"]["0"] == [12358, 24977, 32768]
    assert result["coeff_base_eob"]["3"]["1"]["0"] == [28482, 31505, 32768]
    assert result["coeff_base_eob"]["4"]["1"]["0"] == [10923, 21845, 32768]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n"
    args.output.write_text(payload, encoding="utf-8")
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    print(json.dumps({
        "output": str(args.output),
        "sha256": digest,
        "spec_commit": SPEC_COMMIT,
        "coeff_base_contexts": 42,
        "coeff_br_contexts": 21,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
