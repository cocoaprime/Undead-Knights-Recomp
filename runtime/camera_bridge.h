/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef UK_CAMERA_BRIDGE_H
#define UK_CAMERA_BRIDGE_H
#include "camera_controls.h"

/* One snapshot from the existing host poll, after its interface gate. No extra
 * event pump, physical-L binding, guest-button synthesis or view-matrix write. */
typedef struct UkCameraHost {
    NkInputProfile profile;
    int16_t axes[NK_HOST_AXIS_COUNT];
    uint64_t epoch;
    double seconds;
    uint32_t buttons;
    uint8_t lx, ly;
    bool connected, focused, claimed, scripted;
} UkCameraHost;

typedef struct UkCameraBridge {
    UkCameraState state;
    UkCameraOutput output;
    uint32_t owner, previous_owner, buttons;
    uint64_t epoch;
    double seconds;
    bool begun, prepared, blocked;
} UkCameraBridge;

void uk_camera_bridge_begin(UkCameraBridge *bridge, uint32_t owner);
uint32_t uk_camera_bridge_query(UkCameraBridge *bridge, const UkCameraConfig *config,
    const UkCameraHost *host, uint32_t owner, uint32_t buttons, bool blocked,
    uint32_t direction, uint32_t original_result);
float uk_camera_bridge_weight(const UkCameraBridge *bridge, const UkCameraHost *host,
    uint32_t owner, bool horizontal);
#endif
