/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Normal-camera adapter increment. Zombie aim remains original until its actual
 * game-owned state is established. Logical R conservatively suspends camera. */
#include "camera_bridge.h"
#include <math.h>

void uk_camera_bridge_begin(UkCameraBridge *bridge, uint32_t owner) {
    if (!bridge) return;
    bridge->owner = owner;
    bridge->begun = owner != 0;
    bridge->prepared = false;
}

uint32_t uk_camera_bridge_query(UkCameraBridge *bridge, const UkCameraConfig *config,
    const UkCameraHost *host, uint32_t owner, uint32_t buttons, bool blocked,
    uint32_t direction, uint32_t original_result) {
    const uint32_t directions = NK_PSP_BTN_UP_BIT | NK_PSP_BTN_DOWN_BIT |
                                NK_PSP_BTN_LEFT_BIT | NK_PSP_BTN_RIGHT_BIT;
    if (!bridge || !host || !bridge->begun || bridge->owner != owner ||
        !(direction & directions) || (direction & (direction - 1))) return original_result;
    if (!config || !config->enabled) {
        uk_camera_reset(&bridge->state);
        bridge->output = (UkCameraOutput){0};
        bridge->prepared = false;
        return original_result;
    }
    if (!bridge->prepared) {
        if (host->epoch != bridge->epoch || owner != bridge->previous_owner ||
            buttons != bridge->buttons || blocked != bridge->blocked) {
            double elapsed = host->seconds - bridge->seconds;
            if (owner != bridge->previous_owner) {
                bool rearm = bridge->state.wait_for_neutral;
                uk_camera_reset(&bridge->state);
                bridge->state.wait_for_neutral = rearm;
            }
            UkCameraInput input = {
                .profile = &host->profile, .host_axes = host->axes,
                .buttons = buttons, .lx = host->lx, .ly = host->ly,
                .focused = host->focused, .connected = host->connected,
                .interface_claimed = host->claimed || blocked,
                .scripted_input = host->scripted,
                .camera_allowed = !blocked, .zombie_aim = false
            };
            uk_camera_route(config, &bridge->state, &input, elapsed, &bridge->output);
            bridge->epoch = host->epoch;
            bridge->seconds = host->seconds;
            bridge->buttons = buttons;
            bridge->blocked = blocked;
            bridge->previous_owner = owner;
        }
        bridge->prepared = true;
    }
    return original_result ? original_result : ((bridge->output.camera_dpad & direction) != 0);
}

float uk_camera_bridge_weight(const UkCameraBridge *bridge, const UkCameraHost *host,
    uint32_t owner, bool horizontal) {
    if (!bridge || !host || !bridge->begun || bridge->owner != owner || !bridge->prepared)
        return 1.0f; /* No synthesized query in this original invocation. */
    uint32_t original_axis = horizontal ? NK_PSP_BTN_LEFT_BIT | NK_PSP_BTN_RIGHT_BIT
                                        : NK_PSP_BTN_UP_BIT | NK_PSP_BTN_DOWN_BIT;
    if (bridge->buttons & original_axis) return 1.0f;
    if (bridge->epoch != host->epoch || !host->focused || !host->connected ||
        host->claimed || host->scripted || bridge->blocked) return 0.0f;
    return (float)fabs(horizontal ? bridge->output.camera_x : bridge->output.camera_y);
}
