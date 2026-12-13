"""AOG-001: an immutable observer genome with resumable, gated measurement."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from typing import Any, Iterable


@dataclass(frozen=True, slots=True)
class State:
    x: int
    p: int
    r: int
    mode: int

    def __post_init__(self) -> None:
        for name in ("x", "p", "r", "mode"):
            value = getattr(self, name)
            if type(value) is not int or value not in (0, 1):
                raise ValueError(f"{name} must be an exact bit (integer 0 or 1)")


@dataclass(frozen=True, slots=True)
class Instruction:
    op: str
    args: tuple[Any, ...]


@dataclass(frozen=True, slots=True)
class Genome:
    genome_id: str
    intention_id: str
    instructions: tuple[Instruction, ...]


@dataclass(frozen=True, slots=True)
class Overlay:
    version: str
    active_fields: tuple[str, ...]

    def __post_init__(self) -> None:
        allowed = {"x", "p", "r", "mode"}
        if len(set(self.active_fields)) != len(self.active_fields):
            raise ValueError("overlay fields must be unique")
        if not set(self.active_fields) <= allowed:
            raise ValueError("overlay contains an unknown source field")


@dataclass(frozen=True, slots=True)
class Checkpoint:
    ground_version: str
    source_revision: str
    intention_revision: str
    genome_digest: str
    overlay_digest: str
    pc: int
    registers: tuple[tuple[str, int], ...]
    observed: tuple[tuple[str, int], ...]
    field_reads: int
    instruction_count: int


@dataclass(frozen=True, slots=True)
class ExecutionReceipt:
    status: str
    ground_version: str
    source_revision: str
    intention_revision: str
    genome_digest: str
    overlay_digest: str
    fields_observed: tuple[str, ...]
    result: int | None
    field_reads: int
    instruction_count: int
    checkpoint_pc: int | None
    requested_field: str | None
    receipt_digest: str


@dataclass(frozen=True, slots=True)
class VerificationCertificate:
    ground_version: str
    intention_id: str
    intention_revision: str
    overlay_digest: str
    scope_mode: int
    states_checked: int
    all_match: bool
    result_digest: str


class NeedObservation(Exception):
    def __init__(self, field: str, checkpoint: Checkpoint, receipt: ExecutionReceipt):
        super().__init__(f"additional observation required: {field}")
        self.field = field
        self.checkpoint = checkpoint
        self.receipt = receipt


class CheckpointMismatch(Exception):
    pass


# The program contains both possible branches. The overlay initially permits
# only the x/p/mode fields; the x/r/mode branch is dormant until verified.
GENOME = Genome(
    genome_id="aog001.mode-conditioned-next-x",
    intention_id="predict-next-x",
    instructions=(
        Instruction("LOAD", ("mode", "m")),
        Instruction("JZ", ("m", 6)),
        Instruction("LOAD", ("x", "xv")),
        Instruction("LOAD", ("r", "rv")),
        Instruction("XOR", ("out", "xv", "rv")),
        Instruction("EMIT", ("out",)),
        Instruction("LOAD", ("x", "xv")),
        Instruction("LOAD", ("p", "pv")),
        Instruction("XOR", ("out", "xv", "pv")),
        Instruction("EMIT", ("out",)),
    ),
)

GROUND_VERSION = "aog-ground-v1"
INITIAL_OVERLAY = Overlay("overlay-v1-mode0", ("x", "p", "mode"))
EXPANDED_OVERLAY = Overlay("overlay-v2-mode0-and-mode1", ("x", "p", "mode", "r"))


def _canonical_digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def genome_digest(genome: Genome = GENOME) -> str:
    return _canonical_digest({
        "genome_id": genome.genome_id,
        "intention_id": genome.intention_id,
        "instructions": [asdict(i) for i in genome.instructions],
    })


def overlay_digest(overlay: Overlay) -> str:
    return _canonical_digest({"version": overlay.version, "active_fields": list(overlay.active_fields)})


def state_id(state: State) -> str:
    return f"s-x{state.x}p{state.p}r{state.r}m{state.mode}"


def all_states() -> tuple[State, ...]:
    return tuple(State(x, p, r, mode)
                 for mode in (0, 1)
                 for x in (0, 1)
                 for p in (0, 1)
                 for r in (0, 1))


def reference_result(state: State) -> int:
    """Independent task definition: x XOR p in mode 0; x XOR r in mode 1."""
    return state.x ^ (state.p if state.mode == 0 else state.r)


def _checkpoint(
    ground_version: str,
    source_revision: str,
    intention_revision: str,
    g_digest: str,
    o_digest: str,
    pc: int,
    registers: dict[str, int],
    observed: dict[str, int],
    field_reads: int,
    instruction_count: int,
) -> Checkpoint:
    return Checkpoint(
        ground_version=ground_version,
        source_revision=source_revision,
        intention_revision=intention_revision,
        genome_digest=g_digest,
        overlay_digest=o_digest,
        pc=pc,
        registers=tuple(sorted(registers.items())),
        observed=tuple(sorted(observed.items())),
        field_reads=field_reads,
        instruction_count=instruction_count,
    )


def _receipt(
    status: str,
    ground_version: str,
    source_revision: str,
    intention_revision: str,
    g_digest: str,
    overlay: Overlay,
    observed: dict[str, int],
    result: int | None,
    field_reads: int,
    instruction_count: int,
    checkpoint_pc: int | None,
    requested_field: str | None = None,
) -> ExecutionReceipt:
    record = {
        "status": status,
        "ground_version": ground_version,
        "source_revision": source_revision,
        "intention_revision": intention_revision,
        "genome_digest": g_digest,
        "overlay_digest": overlay_digest(overlay),
        "fields_observed": sorted(observed),
        "result": result,
        "field_reads": field_reads,
        "instruction_count": instruction_count,
        "checkpoint_pc": checkpoint_pc,
        "requested_field": requested_field,
    }
    return ExecutionReceipt(
        status=status,
        ground_version=ground_version,
        source_revision=source_revision,
        intention_revision=intention_revision,
        genome_digest=g_digest,
        overlay_digest=overlay_digest(overlay),
        fields_observed=tuple(sorted(observed)),
        result=result,
        field_reads=field_reads,
        instruction_count=instruction_count,
        checkpoint_pc=checkpoint_pc,
        requested_field=requested_field,
        receipt_digest=_canonical_digest(record),
    )


def execute_genome(
    state: State,
    overlay: Overlay,
    source_revision: str,
    intention_revision: str,
    genome: Genome = GENOME,
    checkpoint: Checkpoint | None = None,
    activation_certificate: VerificationCertificate | None = None,
    ground_version: str = GROUND_VERSION,
) -> ExecutionReceipt:
    """Execute or resume the immutable program under a receiver-owned overlay."""
    g_digest = genome_digest(genome)
    if checkpoint is None:
        pc = 0
        registers: dict[str, int] = {}
        observed: dict[str, int] = {}
        field_reads = 0
        instruction_count = 0
    else:
        if checkpoint.ground_version != ground_version:
            raise CheckpointMismatch("Ground version changed; checkpoint is not compatible")
        if checkpoint.source_revision != source_revision:
            raise CheckpointMismatch("source revision changed; observation cache cannot be replayed")
        if checkpoint.intention_revision != intention_revision:
            raise CheckpointMismatch("intention revision changed; checkpoint is out of scope")
        if checkpoint.genome_digest != g_digest:
            raise CheckpointMismatch("genome changed; checkpoint is not compatible")
        if checkpoint.overlay_digest != overlay_digest(overlay):
            if activation_certificate is None:
                raise PermissionError("overlay change requires a matching verification certificate")
            admit_overlay(activation_certificate, overlay, state.mode,
                          intention_revision=intention_revision, ground_version=ground_version)
        pc = checkpoint.pc
        registers = dict(checkpoint.registers)
        observed = dict(checkpoint.observed)
        field_reads = checkpoint.field_reads
        instruction_count = checkpoint.instruction_count

    while pc < len(genome.instructions):
        ins = genome.instructions[pc]
        instruction_count += 1

        if ins.op == "LOAD":
            field, target = ins.args
            if field not in observed:
                if field not in overlay.active_fields:
                    suspended = _checkpoint(ground_version, source_revision, intention_revision,
                                            g_digest, overlay_digest(overlay), pc, registers,
                                            observed, field_reads, instruction_count - 1)
                    pending_receipt = _receipt("NEED_OBSERVATION", ground_version,
                                               source_revision, intention_revision, g_digest,
                                               overlay, observed, None, field_reads,
                                               instruction_count - 1, pc, field)
                    raise NeedObservation(field, suspended, pending_receipt)
                observed[field] = getattr(state, field)
                field_reads += 1
            registers[target] = observed[field]
            pc += 1
        elif ins.op == "JZ":
            register, target_pc = ins.args
            pc = target_pc if registers[register] == 0 else pc + 1
        elif ins.op == "XOR":
            target, left, right = ins.args
            registers[target] = registers[left] ^ registers[right]
            pc += 1
        elif ins.op == "EMIT":
            (register) = ins.args
            result = registers[register]
            return _receipt("COMPLETE", ground_version, source_revision,
                               intention_revision, g_digest, overlay, observed, result,
                             field_reads, instruction_count, None)
        else:
            raise ValueError(f"unsupported opcode: {ins.op}")

    raise ValueError("genome terminated without EMIT")


def verify_overlay_for_mode(
    overlay: Overlay,
    mode: int,
    states: Iterable[State] | None = None,
    genome: Genome = GENOME,
    intention_revision: str = "intention-v1",
    ground_version: str = GROUND_VERSION,
) -> VerificationCertificate:
    """Exhaustively verify the observer over the declared finite mode slice."""
    if type(mode) is not int or mode not in (0, 1):
        raise ValueError("mode must be 0 or 1")
    selected = tuple(s for s in (states if states is not None else all_states()) if s.mode == mode)
    rows: list[tuple[str, int]] = []
    all_match = True
    for state in selected:
        try:
            receipt = execute_genome(state, overlay, state_id(state), intention_revision,
                                     genome, ground_version=ground_version)
        except NeedObservation:
            all_match = False
            rows.append((state_id(state), -1))
            continue
        match = receipt.result == reference_result(state)
        all_match = all_match and match
        rows.append((state_id(state), receipt.result if receipt.result is not None else -1))
    return VerificationCertificate(
        ground_version=ground_version,
        intention_id=genome.intention_id,
        intention_revision=intention_revision,
        overlay_digest=overlay_digest(overlay),
        scope_mode=mode,
        states_checked=len(selected),
        all_match=all_match,
        result_digest=_canonical_digest(rows),
    )


def admit_overlay(
    certificate: VerificationCertificate,
    overlay: Overlay,
    required_mode: int,
    intention_revision: str = "intention-v1",
    ground_version: str = GROUND_VERSION,
) -> None:
    """Receiver-side promotion gate for one exact Ground, Intention, and mode slice."""
    if certificate.ground_version != ground_version:
        raise PermissionError("certificate addresses a different Ground version")
    if certificate.intention_revision != intention_revision:
        raise PermissionError("certificate addresses a different Intention revision")
    if certificate.intention_id != GENOME.intention_id:
        raise PermissionError("certificate addresses a different intention")
    if certificate.overlay_digest != overlay_digest(overlay):
        raise PermissionError("certificate does not bind this overlay")
    if certificate.scope_mode != required_mode or certificate.states_checked != 8:
        raise PermissionError("certificate does not cover the complete required mode slice")
    if not certificate.all_match:
        raise PermissionError("overlay failed independent task verification")
