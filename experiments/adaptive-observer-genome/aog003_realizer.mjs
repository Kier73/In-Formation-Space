import { createHash } from "node:crypto";

function canonical(value) {
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  if (value && typeof value === "object") {
    return "{" + Object.keys(value).sort().map(k => JSON.stringify(k) + ":" + canonical(value[k])).join(",") + "}";
  }
  return JSON.stringify(value);
}
function digest(value) {
  return createHash("sha256").update(canonical(value), "utf8").digest("hex");
}

export function execute(genome, state, overlay, checkpoint = null, activationVerified = false) {
  const allowed = new Set(["x", "p", "r", "mode"]);
  if (!Array.isArray(genome.instructions)) throw new TypeError("genome.instructions must be an array");
  if (!Array.isArray(overlay.active_fields) || overlay.active_fields.some(f => !allowed.has(f))) {
    throw new TypeError("invalid activation overlay");
  }
  for (const field of ["x", "p", "r", "mode"]) {
    if (!Number.isInteger(state[field]) || (state[field] !== 0 && state[field] !== 1)) {
      throw new TypeError("state coordinates must be exact bits");
    }
  }
  let pc = 0, registers = {}, observed = {}, fieldReads = 0, instructionCount = 0;
  if (checkpoint !== null) {
    if (checkpoint.ground_version !== "aog-ground-v1" ||
        checkpoint.genome_digest !== genome.digest ||
        checkpoint.source_revision !== genome.source_revision ||
        checkpoint.intention_revision !== genome.intention_revision) {
      throw new Error("checkpoint identity mismatch");
    }
    if (checkpoint.overlay_digest !== digest(overlay) && !activationVerified) {
      throw new Error("overlay change requires verified activation");
    }
    pc = checkpoint.pc;
    registers = Object.fromEntries(checkpoint.registers);
    observed = Object.fromEntries(checkpoint.observed);
    fieldReads = checkpoint.field_reads;
    instructionCount = checkpoint.instruction_count;
  }
  while (pc < genome.instructions.length) {
    if (instructionCount >= 1000) throw new Error("instruction budget exceeded");
    const ins = genome.instructions[pc];
    instructionCount += 1;
    const [a, b, c] = ins.args;
    if (ins.op === "LOAD") {
      const [field, target] = ins.args;
      if (!(field in observed)) {
        if (!overlay.active_fields.includes(field)) {
          return {
            status: "NEED_OBSERVATION", requested_field: field, checkpoint_pc: pc,
            observed: Object.entries(observed).sort(), field_reads: fieldReads,
            registers: Object.entries(registers).sort()
          };
        }
        observed[field] = state[field];
        fieldReads += 1;
      }
      registers[target] = observed[field];
      pc += 1;
    } else if (ins.op === "JZ") {
      pc = registers[a] === 0 ? b : pc + 1;
    } else if (ins.op === "XOR") {
      registers[a] = registers[b] ^ registers[c];
      pc += 1;
    } else if (ins.op === "EMIT") {
      const result = registers[a];
      return {
        status: "COMPLETE", result,
        fields_observed: Object.keys(observed).sort(),
        field_reads: fieldReads,
        instruction_count: instructionCount
      };
    } else {
      throw new Error("unsupported opcode: " + ins.op);
    }
  }
  throw new Error("genome terminated without EMIT");
}

if (import.meta.url === `file://${process.argv[1]}`) {
  let input = "";
  for await (const chunk of process.stdin) input += chunk;
  const payload = JSON.parse(input);
  const output = payload.cases.map(item => ({
    id: item.id,
    result: execute(payload.genome, item.state, item.overlay, item.checkpoint ?? null,
                    item.activation_verified ?? false)
  }));
  process.stdout.write(JSON.stringify(output));
}
