#ifndef PIXEL_OBSERVER_LANE_V1_H
#define PIXEL_OBSERVER_LANE_V1_H

/*
 * PIX-009 observer-lane ABI v1.
 *
 * The host owns source identity, Ground/Intention identity, task scheduling,
 * evidence authority and durable structural memory. A plugin receives bounded
 * canonical token records and returns source-bound claims. It does not own or
 * rewrite the source.
 *
 * C ABI only: no C++ standard-library types cross this boundary.
 */

#include <stdint.h>

#if defined(_WIN32)
  #if defined(PIXEL_OBSERVER_LANE_BUILD)
    #define PIXEL_LANE_EXPORT __declspec(dllexport)
  #else
    #define PIXEL_LANE_EXPORT __declspec(dllimport)
  #endif
#else
  #define PIXEL_LANE_EXPORT __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define PIXEL_OBSERVER_LANE_ABI_VERSION 1u

/* Non-error control results. Negative values are failures. */
#define PIXEL_LANE_OK                 0
#define PIXEL_LANE_PENDING            1
#define PIXEL_LANE_QUEUE_FULL         2
#define PIXEL_LANE_UNSUPPORTED        3
#define PIXEL_LANE_INVALID_ARGUMENT  -1
#define PIXEL_LANE_BAD_ABI           -2
#define PIXEL_LANE_INTERNAL_ERROR    -3
#define PIXEL_LANE_CANCELLED         -4

#define PIXEL_LANE_RESULT_OBSERVED     1u
#define PIXEL_LANE_RESULT_HYPOTHESIS   2u
#define PIXEL_LANE_RESULT_AMBIGUOUS    3u
#define PIXEL_LANE_RESULT_FAILED       4u
/*
 * VERIFIED is reserved for host-produced, independently-audited receipts.
 * A plugin returning this status is rejected by AsyncLaneHost v1; plugins
 * should return OBSERVED or HYPOTHESIS and let the host run its verifier.
 */
#define PIXEL_LANE_RESULT_VERIFIED     5u

typedef struct PixelBytesV1 {
    const uint8_t *data;
    uint64_t length;
} PixelBytesV1;

typedef struct PixelMutableBytesV1 {
    uint8_t *data;
    uint64_t capacity;
} PixelMutableBytesV1;

typedef struct PixelDigest256V1 {
    uint8_t bytes[32];
} PixelDigest256V1;

typedef struct PixelObserverLaneContextV1 PixelObserverLaneContextV1;

/*
 * canonical_token_record is canonical UTF-8 JSON describing one AdaptiveToken.
 * It contains the complete token digest, source revision digest, Ground and
 * Intention identity, exact member-unit IDs, evidence references and features.
 */
typedef struct PixelObservationInputV1 {
    PixelDigest256V1 token_digest;
    PixelDigest256V1 source_revision_digest;
    PixelDigest256V1 ground_digest;
    PixelDigest256V1 intention_digest;
    uint64_t first_sequence;
    uint64_t last_sequence;
    uint32_t modality_code;
    uint32_t token_kind_code;
    PixelBytesV1 canonical_token_record;
} PixelObservationInputV1;

typedef struct PixelObservationBatchV1 {
    uint32_t struct_size;
    uint32_t item_count;
    uint64_t request_id;
    PixelDigest256V1 lane_contract_digest;
    uint64_t deadline_ns;       /* 0 means no per-request deadline. */
    uint64_t memory_budget_bytes;
    const PixelObservationInputV1 *items;
} PixelObservationBatchV1;

/*
 * canonical_claim_record must be canonical UTF-8 JSON. The host copies the
 * bytes before calling poll again. A claim must echo token/source/Ground/
 * Intention digests. Plugins must not self-assign VERIFIED; that state is
 * created only by a host-side verifier with its own implementation identity.
 * Intention digests and identify its predicate, value, confidence and evidence.
 * confidence_ppm is integer [0, 1,000,000]; no floating-point confidence crosses
 * the ABI.
 */
typedef struct PixelObservationResultV1 {
    uint32_t struct_size;
    uint32_t result_status;
    uint64_t request_id;
    PixelDigest256V1 token_digest;
    PixelDigest256V1 source_revision_digest;
    PixelDigest256V1 ground_digest;
    PixelDigest256V1 intention_digest;
    PixelDigest256V1 lane_contract_digest;
    uint32_t confidence_ppm;
    uint32_t reserved;
    uint64_t service_ns;
    uint64_t resident_bytes;
    PixelBytesV1 canonical_claim_record;
} PixelObservationResultV1;

typedef struct PixelObserverLaneApiV1 {
    uint32_t abi_version;
    uint32_t struct_size;

    /* Returns a canonical integer-only JSON lane descriptor. The host copies
       the descriptor before the next API call. */
    int32_t (*describe)(PixelBytesV1 *descriptor_json);

    /* Configuration is canonical JSON. The context is owned by the plugin. */
    int32_t (*open)(
        PixelBytesV1 configuration_json,
        PixelObserverLaneContextV1 **context_out
    );

    /*
     * Submit is non-blocking. The plugin MUST copy all batch/token bytes it
     * needs after submit returns. QUEUE_FULL means nothing was accepted.
     */
    int32_t (*submit)(
        PixelObserverLaneContextV1 *context,
        const PixelObservationBatchV1 *batch
    );

    /*
     * Poll writes at most capacity results. Result claim byte spans remain
     * valid only until the next poll/cancel/close call; host copies them
     * immediately. OK with written_count == 0 means no result is ready.
     */
    int32_t (*poll)(
        PixelObserverLaneContextV1 *context,
        PixelObservationResultV1 *results,
        uint32_t capacity,
        uint32_t *written_count
    );

    /* Cancellation is best-effort. A cancelled task must not later appear as
       a successful result; an already-running external side effect is not
       rolled back by this API. */
    int32_t (*cancel)(
        PixelObserverLaneContextV1 *context,
        uint64_t request_id
    );

    /*
     * Export/import plugin-private execution state. Stream cursor and
     * StructuralMemory remain in the host's FileVisor checkpoint. The required
     * byte count is returned even when destination capacity is insufficient.
     */
    int32_t (*export_state)(
        PixelObserverLaneContextV1 *context,
        PixelMutableBytesV1 destination,
        uint64_t *required_bytes
    );
    int32_t (*import_state)(
        PixelObserverLaneContextV1 *context,
        PixelBytesV1 state,
        PixelDigest256V1 configuration_digest
    );

    void (*close)(PixelObserverLaneContextV1 *context);
} PixelObserverLaneApiV1;

/* Every plugin exports this entry point. */
PIXEL_LANE_EXPORT const PixelObserverLaneApiV1 *pixel_observer_lane_v1(void);

#ifdef __cplusplus
} /* extern "C" */
#endif

#endif /* PIXEL_OBSERVER_LANE_V1_H */
