/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef UK_CAMERA_CONTROLS_H
#define UK_CAMERA_CONTROLS_H

#include "nk_input_profile.h"

/* Game-owned context must come from a verified adapter. Logical R alone is
 * insufficient. This core never reads guest addresses or writes a view matrix. */
typedef enum UkStickRole {
    UK_STICK_IDLE, UK_STICK_CAMERA, UK_STICK_AIM, UK_STICK_CAPTURED
} UkStickRole;

typedef struct UkCameraConfig {
    bool enabled;
    NkAxisCalibration x, y;
    float deadzone, exponent, camera_sensitivity, aim_sensitivity, smoothing_seconds;
} UkCameraConfig;

typedef struct UkCameraInput {
    const NkInputProfile *profile;
    const int16_t *host_axes; /* NK_HOST_AXIS_COUNT entries */
    uint32_t buttons;        /* logical PSP actions AFTER the original interface gate */
    uint8_t lx, ly;          /* original gamepad/keyboard/mouse result after that gate */
    bool focused, connected, interface_claimed, scripted_input;
    bool camera_allowed, zombie_aim; /* verified game-owned predicates */
} UkCameraInput;

typedef struct UkCameraState {
    UkStickRole role;
    bool wait_for_neutral;
    double velocity_x, velocity_y;
} UkCameraState;

typedef struct UkCameraOutput {
    UkStickRole role;
    uint32_t buttons; /* original buttons unchanged, except interface capture */
    uint8_t lx, ly;
    bool right_owns_analog;
    /* Normalized guest analog pair for consumers after the game's original
     * byte normalizer. Avoid quantization and a second PSP dead zone. */
    double aim_x, aim_y;
    /* Intent for the original camera's D-pad consumer ONLY, never global UI
     * navigation. Average response and its exact integral in normalized seconds.
     * The adapter retains the original camera's direction, speed and constraints. */
    double camera_x, camera_y, camera_seconds_x, camera_seconds_y;
    uint32_t camera_dpad;
} UkCameraOutput;

void uk_camera_defaults(UkCameraConfig *config);
bool uk_camera_validate(UkCameraConfig *config); /* repairs invalid fields; false if repaired */
void uk_camera_reset(UkCameraState *state);
void uk_camera_route(const UkCameraConfig *config, UkCameraState *state,
                     const UkCameraInput *input, double seconds, UkCameraOutput *out);

#endif
