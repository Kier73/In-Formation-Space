# `gtn_forge/` — Continuous GTN Project & Improvement Studio

A shared, zero-dependency, strictly zero-float build studio inside `In-Formation-Space` where the Git-based 3-model GTN Director (and independent contributors) can observe repository state, discover structural anomalies, synthesize audited micro-projects/improvements, run real tests, and record append-only provenance in an `ifs_verify`-checked ledger.

## Mathematical Shape

$$\mathcal{W}_{\text{IFS}} = \underbrace{\mathcal{D}_{\text{DAG}}}_{\text{E-CPU Observation}} \;\longrightarrow\; \underbrace{\mathcal{V}_{\text{byte}}}_{\text{Zero-Float Byte Vision}} \;\longrightarrow\; \underbrace{\mathcal{R}_{\text{GTN}}}_{\text{3-Model GTN / Fallback Router}} \;\longrightarrow\; \underbrace{\mathcal{A}_{\text{AST+test}}}_{\text{Fail-Closed Audit}} \;\longrightarrow\; \underbrace{\mathcal{H}_{\text{ledger}}}_{\text{ifs\_verify Event Chain}}$$

Every forged project in `gtn_forge/projects/<slug>/` must pass:
1. **Strict path confinement** (`^[a-z][a-z0-9_]{1,40}$`, confined to `gtn_forge/projects/`).
2. **AST zero-float & safety audit** BEFORE writing or executing code (zero `float`/`complex` literals, zero true division `/`, zero `eval`/`exec`/`compile`/`__import__`, zero `SyntaxWarning`).
3. **Real test execution** (`python -W error::SyntaxWarning -m unittest`).
4. **Canonical Metadata v1** + **append-only SHA-256 event-chain ledger** (`gtn_forge/ledger.json`), independently verifiable by `ifs_verify`:
   ```bash
   python -m ifs_verify canonical-check gtn_forge/ledger.json
   python -m ifs_verify event-chain gtn_forge/ledger.json
   ```

## Cross-Repository Provenance

- **Linked / adapted contracts (not duplicated wholesale):**
  - [`Kier73/The-Virtual-Layer`](https://github.com/Kier73/The-Virtual-Layer) (`ad29634` + `vl.gtn_continuous_pipeline`): 3-model Master-Sealed GTN pack (`eg2_spine`, `tier2_code_lm`, `polyploid_cartridges`) and dual-auditor `KeyStateCapsule` governance.
  - [`Kier73/E-CPU`](https://github.com/Kier73/E-CPU) (`f01dcd0`): `INTERNET-006/007` native DAG observation, Git blob SHA-1 content identity, and `PATH-GROUND-003` strong-ETag validation.
  - [`Kier73/Structural-Vision`](https://github.com/Kier73/Structural-Vision) (`2d72581`): windowed byte observation and relational-neighbor residual active attention, adapted here to pure Q16.16 integer arithmetic.
  - [`Kier73/FileVisor`](https://github.com/Kier73/FileVisor) (`7ceb294`): bounded artifact handle discipline.

## Claim Status

| Claim | Status | Boundary |
|---|---|---|
| Zero-float AST audit + `unittest` gate on forged projects | **Verified** | Checked by `gtn_forge/test_gtn_forge.py` on local Python 3.14 & GitHub Actions |
| `ledger.json` conforms to `ifs_verify` Canonical Metadata v1 & event-chain | **Verified** | Checked directly via `python -m ifs_verify canonical-check` and `event-chain` |
| Live 3-model GTN pack routing when `The Virtual Layer` is mounted | **Verified** | Exercised via `--vl-root` against the Master-Sealed 1.83 MiB pack |
| Unbounded autonomous multi-repo self-modification | **Unknown / ambiguous** | Intentionally bounded to allowlisted `gtn_forge/projects/` templates and branch commits |

## Usage

```bash
# Run full GTN Forge self-tests
python -m unittest gtn_forge/test_gtn_forge.py -v

# Forge a new audited project (standalone zero-float mode)
python -m gtn_forge.forge_engine --slug my_observer --prompt "stream http etag byte vision dag"

# Forge using the live 3-model Master-Sealed GTN pack (when The Virtual Layer is adjacent)
python -m gtn_forge.forge_engine --slug my_observer --prompt "stream http etag byte vision dag" --vl-root "../The Virtual Layer"

# Verify ledger with ifs_verify
python -m ifs_verify canonical-check gtn_forge/ledger.json
python -m ifs_verify event-chain gtn_forge/ledger.json
```
