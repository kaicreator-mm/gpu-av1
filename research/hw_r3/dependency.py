"""HW-R3/B02 conservative ready graph for the admitted closed-GOP profile.

Executable design model, not a production scheduler. Numeric nodes represent
fixed, already admitted hypotheses; expansion of context-selected TX shapes
is deliberately deferred. A P-frame reference is an immutable published epoch.
"""
from dataclasses import dataclass
from collections import Counter

def need(ok, msg):
    if not ok:
        raise RuntimeError(msg)

@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    dependencies: tuple[str, ...]
    frame: int
    reference: int | None
    sb: int | None = None

def frame_graph(frame, reference, columns, rows, filter_stages=()):
    need(type(frame) is int and frame >= 0 and (reference is None or reference == frame-1 and frame > 0), "frame reference epoch")
    need(columns>0 and rows>0 and tuple(filter_stages) in ((),("deblock",),("deblock","cdef"),("deblock","cdef","restoration")), "bounded graph profile")
    nodes={}
    def add(name,kind,deps=(),sb=None):
        key=f"{frame}:{name}"
        need(key not in nodes,"duplicate task")
        nodes[key]=Node(key,kind,tuple(deps),frame,reference,sb)
        return key
    source=add("source","source")
    ref=add("reference","published_reference") if reference is not None else None
    motion=add("motion","immutable_motion",(source,ref)) if ref else None
    prev=None
    for sb in range(columns*rows):
        # Intra prediction includes trial-local reconstructed-neighbor
        # dependencies. This conservative SB-level gate does not assert
        # independent intra leaves. Inter prediction uses published ref only.
        deps=(source,motion) if motion else ((source,prev) if prev else (source,))
        numeric=add(f"numeric:{sb}","fixed_prediction_numeric",deps,sb)
        ctx=add(f"context:{sb}","contextual_rd",(numeric,prev) if prev else (numeric,),sb)
        prev=add(f"commit:{sb}","ordered_commit",(ctx,),sb)
    entropy=add("entropy","ordered_entropy",(prev,))
    recon=prev
    for stage in filter_stages:recon=add(stage,"filter",(recon,))
    add("publish","publish",(recon,entropy))
    return nodes

class Readiness:
    def __init__(self,nodes,reference_epoch=None):
        need(bool(nodes),"empty graph")
        self.nodes=nodes
        self.done=set()
        self.reference_epoch=reference_epoch
        frames={n.frame for n in nodes.values()}
        need(len(frames)==1 and all(d in nodes for n in nodes.values() for d in n.dependencies),"graph identity")
    def ready(self):
        return tuple(n for k,n in self.nodes.items() if k not in self.done and set(n.dependencies)<=self.done and (n.kind!="published_reference" or n.reference==self.reference_epoch))
    def complete(self,key,*,frame,reference):
        need(key in self.nodes and key not in self.done,"unknown/duplicate completion")
        n=self.nodes[key]
        need((n.frame,n.reference)==(frame,reference),"stale task epoch")
        need(n in self.ready(),"unready task / unpublished reference")
        self.done.add(key)
    def report(self):
        return dict(completed=len(self.done),total=len(self.nodes),kinds=dict(Counter(n.kind for n in self.nodes.values())))
