# PIX-006 — Compatible multi-observer joins

**Question:** Can independently produced visual, structural, or temporal
measurements be joined without silently combining different source states,
Grounds, or Intentions?

## Contract

An observer return binds observer identity and modality, observer-contract
digest and epoch/sequence, source identity and monotonic revision, source-state
digest, observation Ground, Intention identity/revision, typed fields, and a
canonical content digest.

The join Intention declares a target Ground and either current or snapshot
freshness. A current-state join requires every component pin to match the
currently admitted source pin. A snapshot join remains valid against its
original exact source pin even when the live source later advances.

All requested observers are required. Missing returns produce partial;
unrequested or duplicate identities are refused. Returns with mixed source
pins are refused before values can be combined. Contradictory overlap is
preserved as a conflict witness. No majority or last-writer policy is applied.

## Cross-Ground translation

A return from another Ground requires an explicit GroundMorphism. This finite
fixture maps field names and carries SHA-256 digests of the exact values for
which preservation is asserted. Values outside that witness set are refused.
This is a deliberately narrow, value-scoped morphism, not a general proof of
semantic equivalence or a substitute for GCI's evidence-admitted Ground
lineage.

The join does not authenticate observer identity. GCI-004 already implements
a real loopback mutual-TLS observer fabric and signed, request-bound receipts;
GCI-005 demonstrates why valid signatures still do not establish truth and
why contradictory authenticated readings must be refused. PIX-006 is the
Pixel-side source/Intention/field-join adapter, not a new transport or quorum.

## Partial-join persistence

JoinSession uses FileVisor's actual ArtifactStore, JournalWriter,
JournalReader, and OperationLedger:
- returned observer data is kept as a content-addressed artifact;
- the journal stores its reference, observer identity, and payload digest;
- a process may resume with only a subset of required observations;
- retained observer returns are replayed without re-querying their providers;
- only missing observations need to be obtained after exact source/Intention
  revalidation;
- the final joined result has its own stable operation identity and separate
  commit/publication states.

The crash test kills a child process after the visual observer result has been
retained and journaled, but before the structural observer arrives. Recovery
truncates an uncommitted journal tail, restores the first artifact, obtains
only the missing structural return, composes and publishes the join, then
reconstructs the published state from the journal and FileVisor ledger.

## Reproduction

From the repository root with the PIX-002 pinned cross-repository packages
installed:

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/observer_join \
  -p 'test_*.py' -v
~~~

The tests cover compatible joins, current versus snapshot freshness, mixed
revisions, changed Intentions, overlapping disagreement, partial results,
missing/invalid morphisms, duplicate identities, and hard-crash partial-join
recovery.

## Limits

This is a finite software contract with content digests, not signed observer
receipts. It has one journal writer and uses FileVisor's local operation
ledger; cross-host high-water authority remains E-CPU's separate recovery
lineage. The finite Ground morphism proves only exact equality of the listed
field values under the declared name map. It does not establish transition
congruence, physical sensor truth, or a general sheaf/gluing theorem.
