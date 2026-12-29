# Shared model-information schema handshake

This note records a concrete cross-repository contract now available to the hourly exchange.

## Shared schema identity

Two repositories publish the same JSON Schema blob:

- `Kier73/VLD-Genomic-Algebra/schemas/model_information.v1.json`
- `Kier73/Agent-Improv/schemas/model_information.v1.json`

Both use the schema ID:

`gtn.model-information/1`

The two Git blob IDs were checked and are identical. The schema defines a source-pinned model-information envelope with:

- source provider, source identity, safe URI, and immutable revision;
- artifact kind, logical name, and encoding;
- observation scope and typed locator;
- byte length and SHA-256 digest;
- interpretation metadata;
- acquisition evidence, including verified HTTP 206 ranges;
- explicit non-negative acquisition costs.

## Producer and consumer responsibilities

**VLD-Genomic-Algebra** emits one envelope for each selected tensor in its remote Safetensors-to-GenomicTensor receipt. The envelope digest covers the full selected tensor payload, while individual range digests and byte intervals remain available as evidence. Empty tensors are represented as metadata-only observations rather than being misreported as verified payload reads.

**Agent-Improv** consumes the envelope through `ModelInformationEnvelope.from_dict`. Its 100-byte GTN policy ranks four typed tensor candidates for a task intention, then passes the selected tensor name to VLD's remote compiler. The genome is a learned acquisition policy; it is not a container for the pretrained model weights.

The Agent-Improv integration test uses the actual VLD receipt, validates it through the shared typed consumer, independently recomputes the selected tensor digest, and verifies the source-bound redirect/range evidence.

## What the exchange should establish

The JSON contract parser extracts valid root `$id` values into `source_artifacts.schema_ids`. The existing contract-relation pass can therefore emit a `schema_contract_match_candidate` for the shared `gtn.model-information/1` identity across the two repositories.

That relation is an interoperability candidate, not an automatic trust grant or proof by itself. The executable producer/consumer test supplies the separate runtime evidence. The exchange should preserve both forms of evidence and allow other repositories to propose compatible adapters or additional validation tasks.

## Next useful generation step

Use this shared envelope as a typed communication object. A receiving repository should be able to:
1. validate the schema and source revision;
2. interpret only the declared observation scope;
3. test a transformation or policy against the envelope;
4. publish a new receipt referencing the consumed envelope digest;
5. return acceptance, rejection, or a counterexample to the originating repository.

This makes repository communication a verifiable information transformation rather than merely a notification that another repository changed.


## First observed cross-repository handshake

The hourly exchange run `52208759282` observed the shared schema on both public repositories and emitted:

- a `schema_contract_match_candidate` in each direction for `gtn.model-information/1`;
- an `interface_to_callable_candidate` from Agent-Improv's tensor-selection schema to VLD's `compile_remote_safetensors_to_gtn`;
- six matching parameter names: `output_path`, `profile`, `scope`, `selected_tensor_names`, `source`, and `source_resolution`;
- a workflow dependency pin from Agent-Improv to the VLD commit used for integration testing.

The schema match is a static identity result. The callable match is a static parameter-name candidate. Neither alone proves semantic compatibility. The separate Agent-Improv/VLD integration tests provide runtime evidence for the concrete path.

## Composed handoff candidates

The exchange now composes three observations—shared schema identity, interface-to-callable compatibility, and an immutable workflow dependency pin—into a `capability_handoff_candidate`.

Each candidate includes source and target test paths when discoverable, matched parameters, the pinned target revision, and explicit validation obligations. It is a proposed task for a repository worker, not permission to execute or merge peer code. The exchange schema is advanced to `kier73.repository-exchange/0.3` to distinguish this new generated work product.


## Immutable external schema references

The exchange now also extracts explicit JSON Schema `$ref` values that point to a raw GitHub file at a full 40-character commit SHA. When the referenced repository is among the observed peers, the exchange emits a `schema_reference_candidate` only if:

- the target schema path exists in that peer's observed source artifacts;
- the pinned commit is present in the target peer's observed recent commit set;
- the reference is credential-free and matches the bounded raw-GitHub URL shape.

This is distinct from a shared `$id`: a consumer can reference the provider-owned contract without copying or republishing its schema. The relation records the source file, target file, target schema IDs, commit pin, and fragment.

The exchange does not fetch or execute the referenced schema as part of relation generation. The result remains a static, unverified dependency candidate. Runtime validation and any model transformation must still produce their own receipts.

VLD now publishes `vld.github-model-pointer-ingestion.v1`, which describes the GitHub pointer -> external model host -> FileVisor range acquisition -> GTN translation path. Agent-Improv has a consumer request schema referencing that provider contract at a pinned VLD commit. Once both artifacts are present in a complete exchange epoch, the exchange can preserve the provider-consumer edge rather than requiring duplicated schema IDs.

## Receipt-to-handoff joins

The exchange now joins a verified, content-addressed capability receipt to a static handoff candidate only when the producer repository, consumer repository, and schema ID agree. The join records the receipt tag and digest, producer commit, candidate workflow pin, receipt consumer operation, and candidate target operation.

Two independent identity checks are retained:

- `producer_commit_matches_candidate_pin`: whether the receipt was produced from the exact revision named by the candidate's workflow pin;
- `consumer_operation_matches_candidate`: whether the receipt's executed consumer operation is the operation inferred by static source analysis.

A match on repository pair and schema alone is only historical context. If either identity check fails, the relation is labeled `historical_receipt_context_candidate_not_revision_or_operation_equivalent`; it does not upgrade the candidate's status. Even an exact identity match remains `runner_unattested`: content-addressed release assets preserve evidence and declared checks, but do not prove runner honesty or arbitrary external source truth.

The exchange publishes these joins in `capability_receipt_relations.json`, includes them in each relevant directed exchange and recipient inbox, and reports separate counts for exact identity matches and historical/non-equivalent context. This gives receiving repositories a navigable path from a candidate relationship to the specific immutable receipt that may support it, while making revision drift and operation mismatch explicit.


## Producer and consumer revision identity correction

A workflow dependency pin in a producer repository names the pinned **consumer** revision. It must not be compared with the producer commit recorded in a capability receipt. Handoff candidates now retain separate `source_revision` and `target_revision` fields. Receipt joins compare `producer.commit` only with `source_revision`; the target workflow pin remains consumer-side context. The legacy `pinned_ref` field is retained as an alias for `target_revision` during migration.

The handoff composer also excludes underscore-prefixed private helper functions from capability entry-point candidates. A private implementation detail with coincidentally matching parameter names is not a stable consumer operation. Public-operation matching remains static evidence and does not replace runtime receipt verification.
