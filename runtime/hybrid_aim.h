/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef UK_HYBRID_AIM_H
#define UK_HYBRID_AIM_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define UK_HYBRID_MAX_TARGETS 256
/* Prototype geometry is measured in half-view-height units, positive Y down.
 * The adapter must project actual original eligible targets into this space.
 * A target key must include identity/generation, not a reused pointer alone. */
typedef struct UkHybridTarget {
    uint64_t key;
    double x, y, depth;
    bool eligible, visible;
} UkHybridTarget;

typedef struct UkHybridConfig {
    bool enabled; /* Off until world targeting/presentation adapters are verified. */
    double half_width, half_height;
    double speed, response_seconds, snap_seconds;
    double snap_radius, release_radius;
} UkHybridConfig;

typedef struct UkHybridInput {
    /* Chosen normalized pair after remapping, response and whole-pair arbitration. */
    double x, y;
    bool guidance_owned, interface_claimed;
} UkHybridInput;

typedef struct UkHybridState {
    bool active, wait_for_neutral;
    uint64_t target;
    double free_x, free_y, display_x, display_y, velocity_x, velocity_y;
    double target_x, target_y;
} UkHybridState;

typedef struct UkHybridOutput {
    bool active, timing_stall;
    uint64_t target; /* Zero means free aiming, never an invented guest object. */
    double x, y, free_x, free_y;
} UkHybridOutput;

void uk_hybrid_defaults(UkHybridConfig *config);
bool uk_hybrid_validate(UkHybridConfig *config);
void uk_hybrid_reset(UkHybridState *state);
bool uk_hybrid_step(const UkHybridConfig *config, UkHybridState *state,
    const UkHybridInput *input, const UkHybridTarget *targets, size_t count,
    double seconds, UkHybridOutput *out);
#endif
