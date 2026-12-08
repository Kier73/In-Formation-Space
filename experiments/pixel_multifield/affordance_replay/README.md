# PIX-004 — Affordance-derived actions and revision-bound replay

PIX-004 follows the PIX-003 recommendation to replace a hand-declared browser
action alphabet with candidates derived from visible, accessible controls.
Each candidate is bound to the exact observation and source/Intention epoch
that justified it.

## What is new

1. Candidate actions are formed from visible controls with a button role,
   accessible name, stable control identity, and declared operation mapping.
   Hidden controls are excluded.
2. Native enabled and disabled buttons are distinguished. A custom button
   without an explicit aria-disabled contract has an unknown precondition and
   cannot be dispatched.
3. Candidate identity includes PNG, DOM, and accessibility digests, source
   identity and revision, Ground version, and Intention identity and revision.
4. The fixture advances a private source revision without changing the
   screenshot, DOM, or accessibility snapshot. The old candidate is refused
   as stale even though the frame is byte-for-byte identical.
5. A child process is hard-killed after FileVisor commits a deterministic
   finite-model result and checkpoint but before publication. A new process
   reconstructs the ledger, discards an uncommitted tail, reads the committed
   artifact, and publishes without re-running the transition function.

## Admission states

| Observed condition | Result |
| --- | --- |
| Exact source, Ground, Intention, revision and frame; explicitly enabled | ready |
| Different source or Ground | source_mismatch / ground_mismatch |
| Different Intention revision | intention_mismatch |
| Source revision has advanced | stale_source_revision |
| Frame channels have changed | stale_frame |
| Explicitly disabled | disabled |
| Enabled state not declared | unknown_precondition |

A missing precondition is not silently converted to true.

## Existing mechanisms reused

- In-Formation-Space PIX-003 transition congruence and DCP-003 source/Intention
  revision distinctions.
- Structural-Vision's separate pixel, DOM, and accessibility observations.
- FileVisor's actual OperationLedger, JournalWriter, JournalReader, and
  ArtifactStore, pinned by the parent PIX-002 workflow at
  27064b36f96ab363adb40b50ba02d324a0febfb7.
- E-CPU recovery-lineage principles: local journal integrity is separate from
  quorum-backed high-water authority.
- The independent Summer110622/Pixel project as a reversible RGB-byte baseline,
  not as evidence that RGB triplets outperform byte or BPE tokenization.

The FileVisor implementation is imported from its pinned source; it is not
copied into this experiment.

## Reproduce

Run from the IFS root after installing the parent workflow's pinned
cross-repository dependencies:

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/affordance_replay \
  -p 'test_*.py' -v
~~~

The browser capture uses the workflow's Playwright 1.57.0 and Chromium
installation. The recovery test imports the pinned FileVisor package.

## Evidence boundary

The browser page is local, synthetic, and offline. The committed operation is
a deterministic finite-model transition whose result is stored as an
immutable artifact. This tests result replay and publication; it does not make
an arbitrary browser click, payment, device command, or external application
mutation transactional. A real sink must provide its own idempotent or atomic
effect boundary.

This is a bounded, single-writer fixture, not a distributed anti-rollback
proof, a concurrent-source arbitration protocol, or a guarantee about
arbitrary live applications. The next extension should model action-specific
partial and indeterminate outcomes before introducing a live browser executor.
