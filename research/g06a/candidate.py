#!/usr/bin/env python3
"""Read exactly one bounded raw input; write one exact JSON result."""
import json
import sys
from primitives import Invalid, x01, x03, x01_invalid, x03_invalid, state, encode_state
from scheduler import x07, reject

def pairs(items):
    d={}
    for k,v in items:
        if k in d:raise Invalid('duplicate key')
        d[k]=v
    return d

def noninteger(v):raise Invalid('noninteger token')

def depth_check(b,limit):
    # JSON-aware depth scan, including string escapes, before recursive decoding.
    depth=0;inside=False;escape=False
    for ch in b:
        if inside:
            if escape:escape=False
            elif ch==92:escape=True
            elif ch==34:inside=False
        elif ch==34:inside=True
        elif ch in (91,123):
            depth+=1
            if depth>limit:raise Invalid('depth')
        elif ch in (93,125):depth-=1

def parse(raw,cap,depth):
    if len(raw)>cap:raise Invalid('byte cap')
    depth_check(raw,depth)
    return json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_float=noninteger,parse_constant=noninteger)

def main():
    if len(sys.argv)!=2 or sys.argv[1] not in ('X01-A','X03-A','X07-A'):raise SystemExit(2)
    exp=sys.argv[1];cap=65536 if exp=='X07-A' else 2*1024*1024
    q=None
    try:
        q=parse(sys.stdin.buffer.read(cap+1),cap,12 if exp=='X07-A' else 16)
    except (Invalid,UnicodeError,json.JSONDecodeError,RecursionError,ValueError):
        invalid=True
    else:
        try:
            result={'X01-A':x01,'X03-A':x03,'X07-A':x07}[exp](q)
        except Invalid:
            invalid=True
        else:
            invalid=False
    if invalid:
        if exp=='X01-A':result=x01_invalid()
        elif exp=='X07-A':result=reject(q,'INVALID_REQUEST')
        else:
            live=None
            if isinstance(q,dict) and 'live' in q:
                try:live=encode_state(*state(q['live']))
                except Invalid:pass
            result=x03_invalid(live)
    print(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False))
if __name__=='__main__':main()
