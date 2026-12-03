/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef UK_CAMERA_GUIDANCE_H
#define UK_CAMERA_GUIDANCE_H
#include "camera_controls.h"

/* A game-owned guidance callable grants a scope, not a latched mode inferred
 * from R alone. Native wrapper tokens restore nested scopes on every return. */
typedef struct UkGuidanceScope {
    uint64_t generation, sequence, cookie;
    uint32_t owner;
    bool active;
} UkGuidanceScope;

typedef struct UkGuidanceToken {
    uint64_t generation, cookie, previous_cookie;
    uint32_t previous_owner;
    bool previous_active;
} UkGuidanceToken;

UkGuidanceToken uk_guidance_enter(UkGuidanceScope *scope, uint32_t owner, bool verified);
void uk_guidance_leave(UkGuidanceScope *scope, UkGuidanceToken token);
void uk_guidance_invalidate(UkGuidanceScope *scope);
bool uk_guidance_axis(const UkGuidanceScope *scope, const UkCameraConfig *config,
    UkCameraState *shared_response, const UkCameraInput *input, bool horizontal,
    float *result);
#endif
