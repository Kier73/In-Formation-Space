# PIX-001 — Pixel Data as Tokens: Grounds for Visual and Dynamic Observation

**Status:** Conceptual research proposal. No implementation or experimental result is claimed.  
**Date:** 8 December 2026.  
**Research home:** In-Formation-Space, under the Adaptive Invariant Substrate for Procedural Measurement.

## 0. Research question

Can pixel data be treated as a native token space: not merely converted into image embeddings, OCR strings, or fixed-size patches, but represented as addressable, composable observations from which a system can construct visual measurements and navigate changing visual environments?

The working intuition is:

> A pixel is already a small, typed observation. A field of pixels is a structured arrangement of such observations. A sequence of rendered fields under actions is a visual trace of a changing Ground.

The proposal is that pixel samples, patches, regions, relations, and temporal changes can be treated as different levels of a common visual token system. These levels remain linked to the exact observed source and to the transformations that produced them.

This is not the claim that a pixel is intrinsically meaningful, that a raster is a complete description of a scene, or that every visual task requires raw pixel access. Nor is it a proposal to replace semantic models with a vocabulary of millions of RGB values.

The central question is:

**What is the smallest visual representation that preserves the distinctions required by a declared Intention, and can it be acquired, composed, verified, and resumed without losing its relation to the observed pixels and source state?**

## 1. What is a pixel token?

The phrase pixel token risks conflating four different objects.

### 1.1 Exact sample token

An exact sample token is one sample at one coordinate in one captured raster:

~~~text
PixelSample = (
    frame_id,
    x,
    y,
    sample_format,
    channel_values
)
~~~

For an 8-bit RGBA raster, the sample values are four integers in [0, 255]. Other rasters may use 10-bit, 12-bit, 16-bit, floating-point, indexed-colour, depth, or multi-plane samples. The sample format is part of the meaning of the values.

A pixel value and a pixel occurrence are not the same identity. Two locations can contain identical values while remaining different observations because they occupy different coordinates, frames, and source scopes.

The exact token is therefore not simply an RGB integer. Its address, encoding, frame, and source lineage matter.

### 1.2 Derived patch token

A patch token is a derived observation over a declared region:

~~~text
PatchToken = (
    frame_id,
    region,
    scale,
    observer_or_encoder,
    output,
    source_coverage,
    reconstruction_contract
)
~~~

The output might be exact sample bytes, a histogram, local statistics, an edge map, a learned vector, a codebook index, or another representation. Its contract must state which.

A patch token can be lossless when it retains all samples and their ordering. It is lossy when it retains only statistics, quantized values, or an embedding. A content digest proves the identity of the produced token payload; it does not prove that the payload reconstructs the source region.

### 1.3 Relational token

Visual information is not a bag of independent pixels. A relational token records a typed relation between sample, patch, region, or frame observations.

Useful relations include spatial adjacency and overlap, parent/child refinement across scales, boundary and containment, alignment between frames, occlusion or visibility changes, and region split, merge, entry, exit, and displacement.

These relations should be explicit rather than inferred from a flattened token order alone.

### 1.4 Temporal token

A temporal token is a source-bound difference or transition between observations:

~~~text
VisualTransition = (
    previous_frame,
    action_or_intervention,
    current_frame,
    changed_regions,
    unchanged_witnesses,
    uncertainty
)
~~~

It records more than a difference image. A difference may be caused by a user action, a timer, an animation, a network response, a font or rendering change, or an unknown intervention. The cause is an evidence question, not something a pixel difference can establish by itself.

A browser page viewed at rest, hovered, scrolled, resized, or clicked is a sequence of observations of a stateful Ground under interventions.

## 2. A lattice or graph, not only a string

A raster is two-dimensional. A video or interactive page adds time and action. Serializing samples in row-major order is convenient for transport and storage, but it should not erase the topology that makes them visual.

~~~text
Source bytes / host capture
        |
        v
Decoded sample lattice
  (frame, x, y, channels, format)
        |
        +---- exact pixel tokens
        |
        +---- multi-scale patch tokens
        |       +---- local feature tokens
        |       +---- boundaries / edge relations
        |       +---- region tokens
        |
        +---- cross-scale refinement relations
        |
        +---- cross-frame correspondences
                +---- change / motion / event candidates
                +---- task-relative visual quotient
~~~

The graph retains the relation between every derived token and the exact samples from which it was obtained. It can support multiple coordinate lenses without declaring one to be the universal representation.

Keep three different notions of token count separate:

1. **Sample count:** how many exact pixel samples were observed.
2. **Representation count:** how many derived patch, region, or relational tokens were constructed.
3. **Task-state count:** how many visual states remain distinguishable for the current Intention.

A representation with fewer tokens may be more useful for one task, but it may also erase a distinction required by another task.

### 2.1 Avoid one vocabulary entry per colour

An 8-bit RGB sample has 2^24 possible values; RGBA has 2^32. Treating every possible colour tuple as a separately learned vocabulary entry would create a large, sparse vocabulary, and it would still omit location, scale, channel semantics, and temporal context.

A better exact representation factorizes the sample into channel values while preserving the tuple boundary and coordinate. A higher-level encoder may then construct patch or region tokens.

Candidate encodings include channel-factorized exact samples, packed exact sample tuples, exact fixed-size tiles, adaptive codebook indices with a versioned codebook, and learned patch tokens with an explicit error and reconstruction contract.

The first four can be lossless when they preserve complete sample data. A learned or quantized codebook is generally lossy unless its code and residual data together provide exact reconstruction. A codebook index is not a pixel; it is a reference to an encoder-defined class of pixel patterns.

### 2.2 Coordinate lenses

A sample address must identify its coordinate system: source-image coordinates, decoded-raster coordinates, crop-local coordinates, patch-local coordinates, CSS viewport coordinates, device-pixel coordinates, document or page coordinates, or a declared transformed coordinate system.

A transformation between these systems may be exact, partial, or approximate. Multiplying CSS coordinates by device-pixel ratio may be exact under a pinned viewport and rasterization contract, but a crop, scale, rotation, or perspective warp may be lossy or require interpolation.

The source coordinate and transformed coordinate should both remain available. Otherwise a token may no longer be traceable to the bytes or screen location that produced it.

## 3. Separate byte, raster, and rendered-frame identity

A visual system needs more than one identity boundary.

### 3.1 Source identity

For a PNG, JPEG, WebP, or other image file, source identity concerns the exact encoded bytes and the scope of their observation. VL-64's Generic Byte Fabric already provides a useful model: exact byte identity, completeness, and source/capture evidence are separate. Its PNG recognition currently reports header dimensions and explicitly does not claim pixel decoding.

### 3.2 Decoded-raster identity

Decoding transforms encoded bytes into samples. Its output depends on the decoder and version, format rules, colour management, orientation handling, alpha handling, and other parameters.

A decoded-raster identity should record at least:

~~~text
RasterIdentity = (
    width, height,
    sample_format, channel_order,
    colour_space, transfer_function, alpha_model,
    orientation, row_and_plane_layout,
    decoder_id_and_revision,
    decoded_sample_digest
)
~~~

A digest of the source file and a digest of the decoded raster answer different questions. Different encodings can decode to the same raster; one source can also produce different decoded values under different interpretation profiles. The profile must be pinned whenever exact decoded-pixel equality is claimed.

### 3.3 Rendered-frame identity

A screenshot is the output of a rendering process at a particular state and capture boundary. A browser-frame Ground should record, where available:

- browser engine and version;
- viewport dimensions in CSS pixels;
- device-pixel ratio and raster dimensions;
- zoom, scroll position, and page or frame identity;
- colour profile and relevant rendering settings;
- locale, timezone, fonts, and media preferences when material;
- capture timestamp and sequence;
- action or intervention that preceded capture;
- source revision pins and relevant network responses;
- whether the capture is a viewport, full-page, element, canvas, or other region.

A screenshot digest can establish which raster was captured. It does not, by itself, establish which application state produced it or why.

### 3.4 Content identity and observation evidence

The same decoded raster may be obtained from different sources or capture sessions. Its structural representation can be shared when the decoder contract and raster content agree, while each observation retains its own source, capture time, transport, host, and authority evidence.

Conversely, a source prefix that contains a PNG header is not a complete image Ground. It supports only the header claims actually observed.

This follows the byte-fabric distinction between a Ground digest and an observation digest. It also aligns with FileVisor's source/revision/observation contracts and Structural-Vision's source, representation, Ground, intention, realizer, and receipt contracts.

## 4. Headless browsing as a visual measurement provider

The compelling application is not only static image interpretation. It is observing interactive environments without requiring a human to download and manually inspect every artifact.

A headless browser can act as a host-side measurement provider:

~~~text
Pinned page/source and browser policy
              |
              v
      Headless browser
              |
              +---- viewport screenshot / canvas pixels
              +---- DOM and accessibility observations
              +---- layout and hit-test coordinates
              +---- network and resource events
              +---- action / navigation / scroll trace
              |
              v
       Visual Ground bundle
              |
              v
   Intention-conditioned observers
              |
              v
   next measurement or admitted action
~~~

The pixel raster is one observer of the rendered page. DOM structure, accessibility information, hit-testing, and network events are other observers. They should not be collapsed into one asserted truth.

A rendered page may contain pixels that have no corresponding DOM text node (for example, a canvas or image), while the DOM may contain off-screen or hidden elements that do not appear in the current frame. A button's semantic identity and its visible pixels are related observations, not interchangeable facts.

Disagreement between observers can propose a new measurement:

- a visible control without a corresponding accessible element;
- an accessible element outside the viewport;
- a canvas region whose internal content is not represented by DOM nodes;
- a DOM mutation that does not produce a visible change;
- a visual change with no recorded user action, suggesting an animation, timer, asynchronous response, or unknown intervention.

These are candidate distinctions. Their value depends on the current Intention.

### 4.1 Separate capture authority from action authority

Capturing a frame is not the same as clicking a page. A browser adapter should advertise capabilities separately: read-only metadata and screenshots; DOM or accessibility observation; bounded scroll and viewport changes; hover and focus; form input; navigation; and click or other potentially consequential interaction.

An intention may request an observation, but it cannot grant the host new authority. The host must admit each operation against its own policy and capability contract. External writes, submissions, purchases, authentication changes, and other side effects must not be inferred as permissible from the fact that a page can be rendered.

### 4.2 Headless does not mean deterministic

A screenshot can change because of fonts, antialiasing, browser version, device scale, colour management, network timing, animation, caret blinking, or asynchronous content.

Pin the rendering environment for exact-repeat experiments; represent capture-time and environment metadata explicitly; use tolerance or task-relative comparison only under a declared contract; do not infer a semantic state transition from an unexplained pixel difference; and preserve an unknown or conflicting result when multiple explanations remain possible.

A visually identical frame also does not prove that the underlying page state is identical. Two application states may render the same pixels now but diverge after a future action.

## 5. Bounded I/O and the decoder boundary

FileVisor and VL-64 suggest an important architecture: acquire only the evidence needed, then let a qualified host decoder expose the desired representation.

However, a byte range is not automatically a pixel range.

For PNG, dimensions are available in the header, but image samples are stored through compressed image data and scanline/filter semantics. Reading an arbitrary byte interval does not generally yield the corresponding rectangle of decoded pixels. A decoder may need to process preceding compressed data or the full image stream. Similar format-specific constraints apply elsewhere.

A visual source adapter should advertise its real capabilities:

- metadata-only inspection;
- sequential bounded decoding;
- exact full-raster decode;
- random region decode;
- tiled or pyramid access;
- viewport or element capture from an existing renderer;
- temporal frame capture.

A capability claim such as pixels.region(x, y, w, h) is valid only when the registered realizer can actually satisfy that region request with a declared source, decoding, and memory contract.

For a screen capture, the host may produce an exact bounded raster directly. For a static compressed file, the host may need a format-aware decoder. For a large tiled image, it may read only the requested tiles. These are different acquisition paths and should remain visible in the receipt.

FileVisor's headless PDF.js smoke test is a useful precedent: a headless Chromium browser renders pages through a local PDF range server, while the remote source is read through bounded range requests. The test confirms page navigation and that less than the complete remote PDF is transferred. It does not yet extract pixels as tokens; that would be a new observer attached to the rendered canvas or screenshot.

The developing FileVisor headless runtime specification also distinguishes source pins, observations, interpreter state, journals, artifacts, and checkpoints. A visual session should reuse that separation rather than introduce its own unrelated persistence system.

## 6. How the existing repositories contribute

This proposal composes existing capabilities and open seams. It does not claim that the entire pipeline already exists.

### Structural-Vision: the current patch observer

The current ImageAdapter is a useful first chart over raster data. It converts an image to grayscale, reduces it to a bounded maximum side, and emits patches over grids such as 1×1, 2×2, and 4×4. Each patch contains intensity, variation, min/max, and edge statistics, with refinement relationships between scales.

This is already a multi-scale visual observation graph. But it is intentionally lossy: colour distinctions are removed by grayscale conversion; high-resolution samples are reduced by thumbnailing; local pixel arrangement is summarized by statistics; the current grid schedule is not an intention-conditioned adaptive partition.

It should be retained as one useful observer, not treated as the definition of a pixel token. A future exact-raster observer should coexist with it, providing raw sample identity and optional tiles. The existing patch observer can then be compared against task-specific visual quotients.

### VL-64: bytes as substrate, decoders as host capabilities

VL-64's Generic Byte Fabric separates exact byte capture from optional typed interpretations. It recognizes PNG headers and dimensions without claiming that the pixel payload has been decoded. Its screen-source example is illustrative and requires a host to provide actual frame bytes.

This provides the correct boundary for pixel support: a screen or image decoder is a host-installed capability, not an assumption built into the compact byte core. The byte Ground remains available even when no visual decoder is installed.

### FileVisor: bounded observation and resumable visual work

FileVisor provides remote range reads, strong revision pins, observation receipts, and the headless PDF.js test described above. These capabilities can support visual acquisition and page rendering, but the visual observer must be explicit about whether it received bytes, decoded pixels, a rendered viewport, or a derived patch set.

The headless-runtime document is an architecture direction, not a claim that the complete browser/session/recovery runtime has already been implemented. PIX-001 should integrate through the existing contracts as they mature.

### V.I.P: procedural geometry over visual observations

V.I.P offers candidate operators for organizing and evolving a visual representation:

- the modular hyperbolic FNS connectome can be investigated as a structured relation graph over patches or regions;
- Allen-Cahn morphogen warping can be tested as an adaptive neighbourhood metric when local appearance regimes should remain distinct;
- the weak-form local affine atlas can be tested on repeated visual measurements to identify local dynamics without relying on noisy pointwise derivatives;
- the H¹/sheaf operators can be investigated for consistency across overlapping local descriptions;
- Kuramoto and driven-dissipative operators may be useful for selected periodic, phase-like, or multiscale temporal signals.

These are candidate applications, not established image operators. Each must be tested against a visual baseline and a declared Intention. A nonzero cohomological or graph diagnostic is not automatically an object boundary, occlusion, or semantic contradiction.

The promising idea is compositional: one operator can supply a geometric relation, another can identify local changes, and an independent observer can test whether the combined representation preserves task-relevant distinctions.

### In-Formation-Space: intention, roles, and sufficiency

The Adaptive Invariant Substrate provides the governing process: state the Intention and pin the Ground; instantiate candidate charts; acquire and preserve scoped observations; construct partitions and signatures; attempt typed translations; test task sufficiency; select probes by task contribution and cost; validate with held-out observations and independent evidence; promote, bind, refuse, and preserve lineage.

The DCP-002 role composition is relevant: measurement provider, observer, composer, verifier, receiver, and other roles need not be permanently embodied by different programs. They are typed roles in an operation. DCP-003 is relevant for asynchronous frames and delayed results: a receipt for an earlier screenshot can remain valid for that snapshot while being stale for a current-page intention.

One naming caution: CIG-026's temporal_image describes the exact image of a finite transition map and a mixed-radix encoding of its state set. That is a useful precedent for exact finite image sets and compact encoding, but it is not a raster-image or pixel codec. Likewise, VL-K's guest_image.py is a portable application-image format, not a visual image decoder.

## 7. Intention-relative visual sufficiency

Raw pixel equality is exact but often unnecessarily strong. Conversely, a coarse patch summary may be adequate for one task and dangerously insufficient for another.

Let S be the admitted source or browser-state space; R(s) be the exact rendered raster produced under a pinned rendering profile; O be a visual observation or tokenization; I be an Intention; and T(I,h)(s) be the required task result at horizon h.

The observation is sufficient for that intention and horizon when:

\[
O(R(s_1)) = O(R(s_2))
\;\Longrightarrow\;
T_{I,h}(s_1)=T_{I,h}(s_2)
\]

for all admitted states in the declared domain.

This is task sufficiency, not lossless reconstruction. If the intention is to identify whether a large red warning is present, a compact colour/region observation may suffice. If the intention is to read small text, the same summary may erase a task-critical distinction. If the intention is to click a control safely, a visually sufficient quotient may still not be sufficient for navigation or action admission.

When the representation will drive future actions, transition congruence is a separate obligation. States that share one token class must have equivalent admitted actions and compatible successor classes under the required action set. A lossy visual quotient that answers a current question is not automatically a valid state representation for future browsing.

### 7.1 Transformations and invariants must be scoped

Potentially useful visual transformations include crop and translation; scale and resolution changes; colour-space or brightness changes; small rendering and antialiasing variations; occlusion and partial visibility; viewport and scroll changes; temporal alignment and animation.

None should be declared universally invariant.

A translation may preserve an object-detection task but invalidate a task asking for an exact button coordinate. Grayscale may preserve layout boundaries but erase a colour-coded warning. Resizing may retain global scene identity but remove a one-pixel marker. A crop may preserve a local object label while removing context needed to interpret it.

Each transformation should declare a typed mapping and a preservation obligation:

- **EXACT:** sample or task preservation is proved on the declared domain;
- **CONDITIONAL:** preservation follows from explicit assumptions;
- **APPROXIMATE:** an error or tolerance contract is evaluated;
- **REFUTED:** a concrete visual counterexample violates the claim;
- **UNKNOWN:** evidence or budget is insufficient.

### 7.2 Derived tokens do not create new source information

A patch token, edge token, or codebook index computed deterministically from already observed pixels may make information more navigable or task-effective. It does not create an independent source observation.

A DOM snapshot, accessibility observation, network event, or a new frame after an intervention may contribute additional evidence. Its independence and lineage still need to be assessed; two representations generated by the same renderer are not automatically independent corroboration.

This distinction protects the system against treating a finer token vocabulary as evidence of novelty by itself.

## 8. A candidate Visual Ground contract

The following is a conceptual shape, not a proposed frozen schema:

~~~text
VisualGround
  schema and Ground version
  source identity and source revision pin
  capture identity and observation evidence
  capture kind:
    encoded_image | decoded_raster | viewport | full_page |
    element | canvas | video_frame | sensor_frame
  raster:
    width, height, sample format, channel order
    colour space, transfer function, alpha model, orientation
    row/plane layout
  coordinate lenses:
    source | raster | CSS | device pixel | crop | patch
  decoder / renderer:
    identity, revision, configuration, completeness
  frame:
    sequence, timestamp, predecessor, action/intervention reference
  token layers:
    exact samples, patches, regions, relations, temporal changes
  observers:
    projections and their output contracts
  transitions:
    admitted actions, enabling conditions, successor observations
  invariants:
    exactness, task sufficiency, transition congruence, error bounds
  resources:
    bytes, decoded samples, memory, compute, latency, transport,
    verification, recovery, retained artifacts
  evidence:
    source digests, pixel digest, token digests, receipts, witnesses
~~~

A corresponding pixel-token schema should record exact source coverage and the transformation path:

~~~text
PixelToken
  token_id
  token_kind: exact_sample | exact_tile | patch | region | relation | transition
  frame_id
  coordinate_space
  region_or_sample_coordinates
  sample_encoding_or_encoder_revision
  payload_digest
  parent_token_digests
  source_sample_coverage
  exactness: exact | conditional | approximate | unknown
  reconstruction_or_error_contract
~~~

The exact sample token can be losslessly reconstructed from its sample payload and coordinate. An aggregate token may only support a declared observer projection. A codebook token needs the versioned codebook and any residual data needed by its reconstruction contract.

The receipt must bind the token representation to the source revision, capture, decoder, Intention, realizer, evidence scope, and measured resource vector. A digest binds content; authority and source authenticity require the existing admission and provenance mechanisms.

## 9. The first discriminating experiment: PIX-001

### Question

Can an intention-conditioned observer construct a compact visual token Ground that is sufficient for a declared task, while retaining a path back to exact pixels and refusing when partial observations cannot decide the task?

### Controlled sources

Start with local deterministic inputs, not live public websites:

1. Synthetic rasters with known dimensions, colour values, boundaries, and deliberately small features.
2. Deterministic HTML pages rendered by a pinned headless browser.
3. Pages with a small finite set of actions: hover, focus, click a local state toggle, scroll, and resize.
4. A deliberately ambiguous case where two different underlying states render identically until a later action distinguishes them.

No external navigation, authentication, form submission, or network side effect is needed for the first experiment.

### Candidate representations

Compare at least:

- exact RGBA sample lattice;
- row-major exact pixel sequence with explicit coordinate mapping;
- fixed-size exact tiles;
- Structural-Vision's current grayscale multi-scale patch observer;
- an adaptive multi-scale patch/region graph;
- a two-observer representation that combines pixels with DOM or accessibility observations.

A learned visual codebook can be a later candidate. It should not be necessary to validate the first exactness and sufficiency claims.

### Intentions

Use distinct questions over the same pinned Ground:

- **Exact reconstruction:** reproduce the captured raster exactly.
- **Local feature detection:** detect a small, deliberately placed marker or boundary.
- **Region localization:** report the target's coordinates in a declared space.
- **Visual state discrimination:** distinguish two rendered application states.
- **Action-conditioned prediction:** predict the next observed frame or region after one admitted local action.
- **Continuation:** return to the same page Ground under a changed Intention and determine which additional observations are now required.

The experiment should demonstrate that the selected tokenization can change when the Intention changes, without falsely claiming that the underlying source Ground changed.

### Adversarial controls

Include cases that expose common tokenization errors:

- a one-pixel feature lost by pooling;
- identical colour values at different coordinates;
- identical screenshots produced by different DOM structures;
- the same DOM with a changed visible style;
- a hidden or off-screen element;
- a crop that removes disambiguating context;
- a resize or device-pixel-ratio change;
- a small animation or caret change;
- an asynchronous state change with delayed frame delivery;
- a visual difference caused by a changed rendering environment rather than an application action.

Every false equivalence should produce a concrete counterexample: two states collapsed by the representation but requiring different results or future actions.

### Measurements

Record costs as a vector rather than collapsing incomparable units:

\[
\mathbf C =
(C_{\rm observe}, C_{\rm decode}, C_{\rm compute}, C_{\rm memory},
 C_{\rm transport}, C_{\rm verify}, C_{\rm recover}, C_{\rm retain})
\]

Measure exact sample coverage and decoded-pixel equality; token count by layer and representation size; peak resident memory and decoding work; task value and false equivalence rate; localization error where approximate coordinates are admitted; additional observation required to resolve ambiguity; frame-to-frame transition prediction and held-out performance; independent verification cost; and recovery correctness after an interrupted capture or delayed result.

PSNR, SSIM, or other image similarity metrics may be included for approximate reconstruction, but none should replace exact pixel checks when exactness is claimed, nor task-relative evaluation when the Intention is semantic or interactive.

### Decision outcomes

A successful experiment need not show that one tokenization wins every task. It should show that:

1. the exact sample Ground is unambiguous and replayable;
2. derived token layers preserve their declared source coverage and error bounds;
3. task sufficiency can be tested independently from full reconstruction;
4. an intention change can request additional distinctions without rewriting source history;
5. the planner can refuse when the observation budget or available provider cannot decide the task;
6. asynchronous frames cannot overwrite newer state or silently answer an intention about a different revision;
7. the best representation is selected by task value and measured cost, not token compression alone.

## 10. The larger possibility

If this direction works, pixel tokens could become one instance of a more general procedural observation language.

A pixel token is an addressed sample. A patch token is a local measurement. A region token is a grouping under an observer contract. A temporal token records a change under an admitted intervention. A task-specific quotient retains only the distinctions needed for a declared result or action.

This makes a visual page, a static image, a rendered document, a video frame, and eventually a screen or sensor stream comparable without pretending that they share the same semantics.

The wider system could move between exact bytes and decoded samples; pixel lattices and multi-scale geometry; visual regions and symbolic/DOM descriptions; static representations and action-conditioned transitions; task-sufficient quotients and fuller representations when an Intention changes.

The key is to preserve the mappings, evidence, and uncertainty at every transition.

The frontier is not simply “turn images into tokens.” It is to determine how a visual Ground can be progressively observed, represented, compressed, navigated, and acted upon while keeping the distinctions required by its current Intention.

## 11. Current boundaries and next steps

This document establishes a research direction only.

The current Structural-Vision ImageAdapter is a lossy multi-scale grayscale patch observer, not an exact per-pixel token stream. VL-64 recognizes PNG headers but does not decode general pixel payloads in its compact byte Ground. FileVisor supplies bounded remote range I/O and has a headless browser integration test for PDF.js, but that test does not yet expose rendered pixels as a token Ground. V.I.P's geometric and dynamical operators have not yet been empirically qualified on pixel-token datasets. The complete FileVisor headless runtime and recovery design remains a developing architecture, not a finished general browser runtime.

The next useful construction should be small and discriminating:

1. Define one exact raster capture contract and one exact pixel-sample serialization.
2. Add a host-side pixel decoder/capture provider without changing VL-64's compact byte core.
3. Bind it to Structural-Vision source, representation, Ground, Intention, realizer, and receipt contracts.
4. Build a bounded multi-scale token graph that preserves sample coverage and parent/child relations.
5. Use one simple V.I.P operator over the graph and compare it to deterministic controls.
6. Run the same Ground under two Intentions and test whether the chosen observation quotient changes appropriately.
7. Add headless-browser frame transitions only after static raster exactness and capture provenance are settled.
8. Reuse FileVisor's revision, artifact, journal, and checkpoint contracts for resumability rather than creating a parallel state system.

A pixel-token architecture should be judged by what it can prove it retained, what it can explain it discarded, what it can still determine, and when it knows to ask for another observation.

## 12. Source lineage reviewed

The following repository states and files informed this proposal. They were inspected as existing work; this document does not copy their source code.

| Repository and reviewed revision | Relevant material | Relationship to PIX-001 |
|---|---|---|
| [In-Formation-Space](https://github.com/Kier73/In-Formation-Space/tree/f1d255479c97cba6b2e579b8129de3fe33593566) | Adaptive Invariant Substrate v0.02; DCP-002; DCP-003; CIG-026 temporal image | Governing Intention, Ground, role composition, sufficiency, intervention and recovery concepts |
| [Structural-Vision](https://github.com/Kier73/Structural-Vision/tree/bbf236e870e2a857082f276fd79ff1966aa3c65a) | ImageAdapter; image tests; Ground/Lens/Receipt contracts; finite quotient and online observer | Existing lossy multi-scale patch observer and canonical evidence contracts |
| [VL-64](https://github.com/Kier73/VL-64/tree/e3242bcf5cb51bd54b3b195f4b2148128169380d) | Universal Byte Ground; Generic Byte Fabric; live PNG intention | Exact byte identity, capture scope, optional host decoders, and PNG header-only boundary |
| [FileVisor](https://github.com/Kier73/FileVisor/tree/27064b36f96ab363adb40b50ba02d324a0febfb7) | HTTP range reader; progressive observer; browser PDF smoke test; headless runtime/recovery design | Bounded remote I/O, revision pins, headless PDF.js rendering path, and resumable visual-session boundary |
| [V.I.P](https://github.com/Kier73/V.I.P/tree/797a56f83a38387efb5417b2e99b53aaf7554e5a) | Connectome; morphogenesis; observed-reality operators; Stage 17 bridge | Candidate procedural geometry, adaptive relations, and validation operators to qualify on visual inputs |

### Terminology and evidence cautions

- CIG-026's “temporal image” is the mathematical image of a finite transition map. It is not a decoded raster or a pixel codec.
- VL-K's “guest image” is a portable application image. It is not a visual image representation.
- A passing experiment on local deterministic screenshots would qualify only its stated browser, decoder, fixture, Intention, and resource boundaries.
- A digest proves content identity relative to the digest computation. It does not prove source authenticity, authorization, semantic correctness, or physical independence.
- A compact visual tokenization is not automatically a sufficient Ground, and a sufficient current-task quotient is not automatically safe for future navigation.
