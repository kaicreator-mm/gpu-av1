"""Compose B01 exact DC preparation and B02 resident batching.

No new device ownership, scheduler, fallback, or physical authority.
Enter inside the inherited packed Anchor/native cost scope, on the selected
codec module, before the lookahead captures its preparation callback.
"""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need
from dc_prepare import candidate_scope as dc_scope
from resident_lookahead import resident_scope

@contextmanager
def preparation(encoder,device,pin,variant="auto"):
    native=device.native
    need(device.d01_byte_pixels is True and native.d01_byte_pixels is True
         and encoder.__globals__["ac"] is __import__("ac_wire"),"combined exact Q byte route")
    with dc_scope(encoder,native,pin,variant) as lookup:
        yield lookup

@contextmanager
def combined_scope(*,packed_pin,threshold_pin,variant="auto"):
    import wide_persistent as wp
    with resident_scope(packed_pin=packed_pin):
        base=wp.encode_stream
        def stream(*args,**kw):
            dev=kw["device"];enc=kw["encode_frame"]
            need(dev is not None and kw["native"] is dev and dev.qindex==208,
                 "combined resident Q208 scope")
            with preparation(enc,dev,threshold_pin,variant) as lookup:
                receipt=base(*args,**kw)
                dc=lookup.finish()
                r=receipt["r8_resident_lookahead"]["lookahead"]
                need(dc["pairs"]==r["prepared"]==r["prepared_consumed"],
                     "combined preparation retirement")
                receipt["r8_dc_prepare"]=dc
                return receipt
        with patch.object(wp,"encode_stream",stream):
            yield
