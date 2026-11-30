"""Open developer checks for the envelope diagnostic, not independent Oracle."""
from pathlib import Path
import struct
from wire_probe import inspect, obus, leb, CAP

def reject(call, reason):
    try: call()
    except ValueError as e: assert str(e)==reason,(e,reason)
    else: raise AssertionError(reason)

def main():
    intra=Path('intra.ivf').read_bytes();inter=Path('inter.ivf').read_bytes()
    for data,n in [(intra,12),(inter,1)]:
        d=inspect(data);assert len(d['packets'])==12
        assert sum(o['type']==1 for p in d['packets'] for o in p['obus'])==n
        assert sum(o['type']==6 for p in d['packets'] for o in p['obus'])==12
    assert leb(b'\xff\xff\xff\xff\x0f',0)==(0xffffffff,5)
    assert leb(b'\x80\x00',0)==(0,2)
    assert leb(b'\x80'*7+b'\x00',0)==(0,8)
    cases=[(lambda:inspect(intra[:31]),'IVF_HEADER_TRUNCATED'),
           (lambda:inspect(b'BAD!'+intra[4:]),'IVF_HEADER_OUT_OF_SCOPE'),
           (lambda:inspect(intra[:24]+struct.pack('<I',13)+intra[28:]),'IVF_COUNT_MISMATCH'),
           (lambda:inspect(intra[:-1]),'IVF_PACKET_TRUNCATED'),
           (lambda:inspect(intra+b'\x00'),'IVF_PACKET_HEADER_TRUNCATED'),
           (lambda:inspect(b' '* (CAP+1)),'FILE_CAP'),
           (lambda:obus(b'\x92\x00'),'OBU_HEADER_BITS'),
           (lambda:obus(b'\x13\x00'),'OBU_HEADER_BITS'),
           (lambda:obus(b'\x16\x00'),'OBU_EXTENSION_OUT_OF_SCOPE'),
           (lambda:obus(b'\x10'),'OBU_SIZE_REQUIRED'),
           (lambda:obus(b'\x12\x80'),'LEB_TRUNCATED'),
           (lambda:obus(b'\x12'+b'\x80'*8),'LEB_UNTERMINATED'),
           (lambda:obus(b'\x12\x80\x80\x80\x80\x10'),'LEB_OVERFLOW'),
           (lambda:obus(b'\x32\x02\x00'),'OBU_PAYLOAD_TRUNCATED'),
           (lambda:obus(b'\x0a\x00'),'SEQUENCE_EMPTY'),
           (lambda:obus(b'\x0a\x01\x18'),'SEQUENCE_OUT_OF_SCOPE'),
           (lambda:obus(b'\x12\x01\x00'),'DELIMITER_NONEMPTY'),
           (lambda:obus(b'\x02\x00'),'OBU_TYPE_OUT_OF_SCOPE'),
           (lambda:obus(b'\x12\x00'*4097),'OBU_COUNT_CAP'),
           (lambda:obus(b''),'EMPTY_PACKET')]
    for f,reason in cases: reject(f,reason)
    print('WIRE_PROBE_DEV_PASS positive_streams=2 leb_boundaries=3 rejection_cases='+str(len(cases)))
if __name__=='__main__':main()
