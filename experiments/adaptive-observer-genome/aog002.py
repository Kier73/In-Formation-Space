"""AOG-002: task sufficiency versus transition congruence on a finite Ground."""
from __future__ import annotations
from dataclasses import dataclass
from itertools import product
from typing import Callable, Iterable

@dataclass(frozen=True, order=True)
class State:
    x: int
    p: int
    r: int
    mode: int
    def __post_init__(self):
        if any(type(v) is not int or v not in (0, 1) for v in (self.x,self.p,self.r,self.mode)):
            raise ValueError("state coordinates must be exact bits")
    def flip(self, field: str) -> "State":
        if field not in ("x","p","r","mode"):
            raise ValueError(f"unknown action: {field}")
        values={"x":self.x,"p":self.p,"r":self.r,"mode":self.mode}
        values[field]^=1
        return State(**values)

def ground() -> tuple[State,...]:
    return tuple(State(*v) for v in product((0,1),repeat=4))
def task(s:State)->int:
    return s.x ^ (s.p if s.mode==0 else s.r)
ACTIONS=("x","p","r","mode")
def partition_by(states:Iterable[State],key:Callable[[State],object]):
    groups={}
    for s in states: groups.setdefault(key(s),[]).append(s)
    return tuple(sorted((tuple(sorted(g)) for g in groups.values()),key=lambda b:b[0]))
def block_index(partition):
    return {s:i for i,b in enumerate(partition) for s in b}
def task_sufficient(partition):
    return all(len({task(s) for s in b})==1 for b in partition)
def transition_counterexample(partition,actions=ACTIONS):
    index=block_index(partition)
    for block in partition:
        for i,left in enumerate(block):
            for right in block[i+1:]:
                for action in actions:
                    ls,rs=left.flip(action),right.flip(action)
                    if index[ls]!=index[rs]:
                        return {"left":left,"right":right,"action":action,
                                "left_successor":ls,"right_successor":rs,
                                "left_target_block":index[ls],"right_target_block":index[rs]}
    return None
def transition_congruent(partition,actions=ACTIONS):
    return transition_counterexample(partition,actions) is None
def refine_to_congruence(initial,actions=ACTIONS):
    partition=initial
    while True:
        index=block_index(partition); refined=[]
        for block in partition:
            groups={}
            for s in block:
                signature=tuple(index[s.flip(a)] for a in actions)
                groups.setdefault(signature,[]).append(s)
            refined.extend(tuple(sorted(g)) for g in groups.values())
        nxt=tuple(sorted(refined,key=lambda b:b[0]))
        if nxt==partition: return partition
        partition=nxt
def projection_partition(fields):
    allowed={"x","p","r","mode"}
    if len(set(fields))!=len(fields) or not set(fields)<=allowed:
        raise ValueError("fields must be unique Ground coordinates")
    return partition_by(ground(),lambda s:tuple(getattr(s,f) for f in fields))
def summarize():
    task_part=partition_by(ground(),task)
    initial=projection_partition(("x","p","mode"))
    full=projection_partition(("x","p","r","mode"))
    witness=transition_counterexample(task_part)
    stable=refine_to_congruence(task_part)
    two_state_orbits=all(len(b)==2 and b[0].mode==b[1].mode and
        (b[0].x^b[1].x,b[0].p^b[1].p,b[0].r^b[1].r)==(1,1,1) for b in stable)
    return {"experiment":"AOG-002","ground_states":len(ground()),"actions":list(ACTIONS),
        "task_partition_blocks":len(task_part),
        "task_partition_is_task_sufficient":task_sufficient(task_part),
        "task_partition_is_transition_congruent":transition_congruent(task_part),
        "task_partition_counterexample":{k:(list(v.__dict__.values()) if isinstance(v,State) else v)
            for k,v in witness.items()} if witness else None,
        "initial_projection_blocks":len(initial),
        "initial_projection_task_sufficient":task_sufficient(initial),
        "full_projection_blocks":len(full),
        "full_projection_task_sufficient":task_sufficient(full),
        "full_projection_transition_congruent":transition_congruent(full),
        "stable_refinement_blocks":len(stable),
        "stable_refinement_is_task_sufficient":task_sufficient(stable),
        "stable_refinement_is_transition_congruent":transition_congruent(stable),
        "stable_refinement_is_singleton":all(len(b)==1 for b in stable),
        "stable_refinement_is_two_state_orbits":two_state_orbits,
        "stable_refinement":[[[s.x,s.p,s.r,s.mode] for s in b] for b in stable]}
