# Hourly repository exchange — staged implementation

**Status:** hourly exchange, bounded external research acquisition, typed README relations, and bounded static source-contract observation are live.

This experiment creates a directed peer exchange for the 28 repositories explicitly selected by the project owner (the 24 Virtual Layer ecosystem peers plus `Kier73/math`, `Kier73/formal-math`, `Kier73/formal-papers`, and `Kier73/rea`). Each hourly run observes public repository metadata, recent commit summaries, recent GitHub Actions run summaries, and a bounded README excerpt. It then publishes one directed message for every ordered pair of distinct peers and a complete inbox for every recipient. Each run also queries the allowlisted arXiv Atom API for up to 30 recent papers across selected AI, language, learning, software-engineering, distributed-computing, and mathematical categories. Paper metadata and abstracts are hashed and ranked into repository inboxes as retrieval leads. The collector extracts typed README claims for operations, invariants, interfaces, and evidence, retaining line references and claim digests. It also samples a bounded set of public source files, package modules (discovered via `__init__.py` package trees and standard source roots), schemas, workflows, and tests; Python is parsed with the standard-library AST, including TypedDict, Protocol, dataclass, NamedTuple, Pydantic-style model declarations, and declared versioned schema URIs; JSON contracts are structurally traversed, and YAML workflow files are parsed for static cross-repo dependency pins. Static callable signatures, assertion guards, test names, schema URIs, workflow pins, and interface fields retain source paths, line numbers where available, content hashes, and record digests. Cross-repository interface-to-callable matches are proposed when parameter fields overlap or an operation identifier matches; shared schema URIs and workflow pins are emitted as explicit static contract/dependency observations.

For 28 peers, each successful epoch contains **756 directed messages** and **28 inboxes**, with each inbox receiving the other 27 peers' messages.


## External research and capability peers

The exchange includes four explicitly classified external resources in addition to
the 24 Virtual Layer ecosystem repositories:

- `Kier73/math` (`openai/math`) — mathematical research corpus.
- `Kier73/formal-math` (`anthropics/formal-math`) — formalized Lean mathematics.
- `Kier73/formal-papers` (`google-deepmind/formal-papers`) — formalized papers and
  the shared PaperLib library.
- `Kier73/rea` (`morluto/rea`) — software reverse-engineering capability.

Each observation records its `repository_role`, upstream repository identity,
fork status, and declared SPDX license when GitHub provides them. The role is a
routing hint, not a trust or correctness assertion. These resources remain
different kinds of evidence: a manuscript is not a theorem, a Lean declaration
may depend on explicit axioms or imperfect translations, and a reverse-engineered
behavior report is bounded by the inspected artifact and runtime evidence.

The current exchange observes repository metadata, README claims, recent commits,
Actions summaries, and a bounded sample of source files. It does **not** ingest
the full mathematical manuscript corpus, execute REA, or treat REA's local
analysis tools as available on GitHub-hosted runners. Dedicated, provenance-aware
intake adapters are required before paper content, Lean projects, or REA evidence
can be used as training or verification material.

## Why this is a first-stage implementation

The first relation detector is deterministic and explainable. It removes common language, URLs, Markdown presentation, code fences, and common build/documentation boilerplate before comparing vocabulary. It records shared terms, distinct terms, and Jaccard similarity. These are *candidate lexical relationships*, not semantic discoveries. The first live epoch initially produced 414 raw candidates; inspection showed substantial boilerplate contamination, so the tokenizer was tightened before treating later counts as useful signals. The original epoch remains immutable as a baseline.

The workflow does not execute peer code, write to peer repositories, merge pull requests, or treat a green workflow as proof of a repository's scientific claims. External acquisition is allowlisted to `export.arxiv.org`, limited to 2 MB and 20 seconds, requires an Atom/XML content type, rejects non-allowlisted redirects and prohibited XML declarations, and stores only bibliographic metadata plus bounded abstracts. It is not a general-purpose crawler. Each external match is labelled `retrieval_lead_only`; lexical overlap does not establish relevance or validate a paper. Typed README claims are `textual_claim_unverified`; structural relation candidates are `structural_lexical_candidate_only`; source signatures, schema fields, assertions, and test names are static observations, not proof of runtime behavior; interface-to-callable matches are `static_contract_candidate_unverified`. No peer source is imported or executed. These are scaffolds for review, not proof of compatibility or capability.

## Public-ledger privacy boundary

In-Formation-Space is public. Therefore the collector checks repository visibility before retrieving content. For private or unknown-visibility peers it records only a visibility status and a digest of minimal metadata; it does **not** copy descriptions, README text, commit messages, workflow names, or code into this public ledger. This prevents private source content from leaking into a public exchange. A private ledger is needed for full participation by private peers.

## GitHub Actions setup

The workflow runs hourly at minute 17 UTC and can also be dispatched manually. The 28 selected repositories were checked during setup and are currently public, so the workflow uses the built-in GitHub Actions token to read public GitHub API resources and commits only to In-Formation-Space. No additional credential or GitHub App is required for this public-repository configuration.

The collector checks visibility before reading repository content. If a selected repository becomes private or its visibility cannot be established, it withholds its content from this public ledger. If the network is later expanded to private repositories, move the complete exchange ledger to a private repository and configure a GitHub App with Contents: read and Actions: read across the selected peers; do not copy private repository content into this public ledger.

## Ledger layout

Each run writes an immutable UTC epoch under:

`exchange-ledger/YYYY/MM/DD/HHMMSSZ-run-RUNID-attempt-ATTEMPT/`

- `summary.json` — counts and claim boundaries
- `observations.json` — per-peer observations and source revisions
- `exchanges.json` — all directed messages and static contract relations
- `capability_handoffs.json` — composed schema/signature/workflow-pin task candidates
- `external_sources.json` — bounded external research observations, source and content hashes\n- `observations.json` — includes typed structural profiles and source-bound README claims\n- `exchanges.json` — includes typed structural relation candidates with claim digests
- `inboxes/` — each recipient's incoming peer messages, contract relations, and capability handoff candidates

The Actions run is the execution/build record. The ledger stores the generated observation payload. Failed or inaccessible peers remain explicit; they are not silently dropped.

## Reproduction

```bash
python -m unittest discover -s experiments/repository-exchange -p 'test_*.py' -v
python experiments/repository-exchange/exchange.py --output /tmp/repository-exchange
```

The live collector requires outbound HTTPS access to the GitHub REST API and an optional token in `PEER_GITHUB_TOKEN`. Unit tests use no network.

## Next stages

1. Validate the 28-peer hourly pulse and durable ledger.
2. Add bounded, allowlisted external research acquisition; the first arXiv Atom adapter is now implemented.
3. Add source-type-specific acquisition for Crossref/OpenAlex, RSS, datasets and documentation, preserving license/terms notes and parser provenance.
4. Extend source observations into richer capability contracts and invariant-aware comparisons. The bounded Python/JSON/YAML parser now extracts versioned JSON Schema IDs.
5. Compose shared schema matches, interface-to-callable candidates, and pinned workflow dependencies into explicit capability handoff candidates. These remain unverified task proposals.
6. Route handoff candidates to independent verification in the relevant peer repositories. Only tested or proved capabilities are promoted.

The exchange output uses `kier73.repository-exchange/0.3`. Capability handoffs are derived static candidates; they do not execute peer code, authorize changes, or establish semantic equivalence.

The first stage intentionally prioritizes trustworthy observation and recoverable communication over speculative autonomy.
