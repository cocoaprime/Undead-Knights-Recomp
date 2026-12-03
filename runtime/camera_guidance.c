/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "camera_guidance.h"

UkGuidanceToken uk_guidance_enter(UkGuidanceScope *scope, uint32_t owner, bool verified) {
    UkGuidanceToken token = {0};
    if (!scope) return token;
    token.generation = scope->generation;
    token.cookie = ++scope->sequence;
    token.previous_cookie = scope->cookie;
    token.previous_owner = scope->owner;
    token.previous_active = scope->active;
    scope->cookie = token.cookie;
    scope->owner = owner;
    scope->active = verified && owner != 0;
    return token;
}

void uk_guidance_invalidate(UkGuidanceScope *scope) {
    if (!scope) return;
    scope->generation++;
    scope->active = false;
    scope->owner = 0;
    scope->cookie = 0;
}

void uk_guidance_leave(UkGuidanceScope *scope, UkGuidanceToken token) {
    if (!scope) return;
    if (scope->generation != token.generation || scope->cookie != token.cookie || !token.cookie) {
        uk_guidance_invalidate(scope); /* Never restore a captured or stale owner. */
        return;
    }
    scope->cookie = token.previous_cookie;
    scope->owner = token.previous_owner;
    scope->active = token.previous_active;
}

bool uk_guidance_axis(const UkGuidanceScope *scope, const UkCameraConfig *config,
    UkCameraState *shared_response, const UkCameraInput *input, bool horizontal,
    float *result) {
    if (!scope || !scope->active || !input || !result) return false;
    UkCameraInput guidance = *input;
    guidance.zombie_aim = true;
    guidance.camera_allowed = false;
    UkCameraOutput output;
    uk_camera_route(config, shared_response, &guidance, 0, &output);
    if (!output.right_owns_analog) return false; /* Leave original result bits untouched. */
    *result = (float)(horizontal ? output.aim_x : output.aim_y);
    return true;
}
