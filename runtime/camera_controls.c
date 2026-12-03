/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Project-authored context routing/response. Activation requires a verified
 * title adapter; synthetic tests cannot establish actual camera/aim ownership. */
#include "camera_controls.h"

#include <math.h>
#include <string.h>

static double limit(double value, double low, double high) {
    return value < low ? low : value > high ? high : value;
}

void uk_camera_defaults(UkCameraConfig *config) {
    if (!config) return;
    memset(config, 0, sizeof(*config));
    config->x.host_axis = NK_HOST_AXIS_RIGHTX;
    config->y.host_axis = NK_HOST_AXIS_RIGHTY;
    config->x.min_val = config->y.min_val = -32768;
    config->x.max_val = config->y.max_val = 32767;
    config->deadzone = 0.15f;
    config->exponent = 1.6f;
    config->camera_sensitivity = config->aim_sensitivity = 1.0f;
    config->smoothing_seconds = 0.04f;
    /* Off until the game-owned adapter and settings are integrated/qualified. */
}

static bool axis_valid(const NkAxisCalibration *axis) {
    return axis->host_axis >= NK_HOST_AXIS_LEFTX && axis->host_axis < NK_HOST_AXIS_COUNT
        && axis->min_val < axis->rest && axis->rest < axis->max_val;
}

bool uk_camera_validate(UkCameraConfig *config) {
    if (!config) return false;
    UkCameraConfig defaults;
    uk_camera_defaults(&defaults);
    bool valid = true;
    if (!axis_valid(&config->x)) { config->x = defaults.x; valid = false; }
    if (!axis_valid(&config->y) || config->x.host_axis == config->y.host_axis) {
        config->x = defaults.x; config->y = defaults.y; valid = false;
    }
#define VALIDATE(field, low, high) do { \
    if (!isfinite(config->field) || config->field < (low) || config->field > (high)) { \
        config->field = defaults.field; valid = false; \
    } \
} while (0)
    VALIDATE(deadzone, 0.0f, 0.5f);
    VALIDATE(exponent, 1.0f, 4.0f);
    VALIDATE(camera_sensitivity, 0.05f, 4.0f);
    VALIDATE(aim_sensitivity, 0.05f, 4.0f);
    VALIDATE(smoothing_seconds, 0.0f, 0.25f);
#undef VALIDATE
    return valid;
}

void uk_camera_reset(UkCameraState *state) {
    if (state) memset(state, 0, sizeof(*state));
}

static double calibrated(int16_t raw, const NkAxisCalibration *axis) {
    double value = (double)raw - axis->rest;
    value /= value < 0 ? (double)axis->rest - axis->min_val
                      : (double)axis->max_val - axis->rest;
    return limit(axis->inverted ? -value : value, -1.0, 1.0);
}

static uint8_t analog_byte(double value) {
    value = limit(value, -1.0, 1.0);
    return value <= -1.0 ? 0 : (uint8_t)(128 + (int)lround(value * 127.0));
}

static double response(double target, double *velocity, double seconds, double tau) {
    if (tau == 0) { *velocity = target; return target * seconds; }
    const double decay = exp(-seconds / tau);
    const double integral = target * seconds + (*velocity - target) * tau * (1.0 - decay);
    *velocity = target + (*velocity - target) * decay;
    return integral;
}

static bool axes_owned_by_original(const UkCameraConfig *config, const NkInputProfile *profile) {
    if (!profile) return false;
    for (int i = 0; i < NK_PSP_AXIS_COUNT; i++)
        if (profile->axes[i].host_axis == config->x.host_axis ||
            profile->axes[i].host_axis == config->y.host_axis) return true;
    return false;
}

void uk_camera_route(const UkCameraConfig *requested, UkCameraState *state,
                     const UkCameraInput *input, double seconds, UkCameraOutput *out) {
    if (!out) return;
    memset(out, 0, sizeof(*out));
    out->lx = out->ly = 128;
    if (!state || !input) return;
    out->buttons = input->buttons;
    out->lx = input->lx; out->ly = input->ly;
    if (!requested || !requested->enabled || input->scripted_input) {
        uk_camera_reset(state); return;
    }
    UkCameraConfig config = *requested;
    (void)uk_camera_validate(&config);
    double x = 0, y = 0;
    if (input->host_axes && input->connected) {
        x = calibrated(input->host_axes[config.x.host_axis], &config.x);
        y = calibrated(input->host_axes[config.y.host_axis], &config.y);
    }
    const double radius = hypot(x, y);
    const bool neutral = radius <= config.deadzone;
    const bool captured = input->interface_claimed || !input->focused;
    if (captured || !input->connected) {
        uk_camera_reset(state);
        state->role = out->role = UK_STICK_CAPTURED;
        state->wait_for_neutral = true;
        /* A missing pad cannot suppress original keyboard/mouse controls. The
         * existing interface gate remains responsible for the disconnect pause. */
        if (captured) { out->buttons = 0; out->lx = out->ly = 128; }
        return;
    }
    if (neutral) state->wait_for_neutral = false;
    const bool logical_r = (input->buttons & NK_PSP_BTN_RTRIGGER_BIT) != 0;
    UkStickRole role = UK_STICK_IDLE;
    if (!axes_owned_by_original(&config, input->profile) && !state->wait_for_neutral) {
        if (logical_r && input->zombie_aim) role = UK_STICK_AIM;
        else if (!logical_r && !input->zombie_aim && input->camera_allowed) role = UK_STICK_CAMERA;
    }
    if (role != state->role || neutral) {
        state->velocity_x = state->velocity_y = 0;
    }
    state->role = out->role = role;
    if (neutral || role == UK_STICK_IDLE) return;
    /* Radial response preserves direction; diagonals saturate at unit magnitude. */
    const double magnitude = pow((fmin(radius, 1.0) - config.deadzone) /
                                 (1.0 - config.deadzone), config.exponent);
    x = x / radius * magnitude; y = y / radius * magnitude;
    if (role == UK_STICK_AIM) {
        const double gain = config.aim_sensitivity;
        const double scale = gain / fmax(1.0, hypot(x * gain, y * gain));
        out->aim_x = x * scale; out->aim_y = y * scale;
        out->lx = analog_byte(x * scale); out->ly = analog_byte(y * scale);
        /* Whole-pair priority: opposite sticks never add/cancel and a neutral
         * right stick restores the unchanged original left/keyboard/mouse pair. */
        out->right_owns_analog = true;
        return;
    }
    if (!isfinite(seconds) || seconds <= 0 || seconds > 0.1) {
        state->velocity_x = state->velocity_y = 0;
        return; /* Never integrate a pause/stall backlog. */
    }
    const double gain = config.camera_sensitivity;
    const double scale = gain / fmax(1.0, hypot(x * gain, y * gain));
    x *= scale; y *= scale;
    /* Physical/remapped D-pad has authority on its axis. It is never removed or
     * cancelled by an opposing synthetic camera direction. */
    if (input->buttons & (NK_PSP_BTN_LEFT_BIT | NK_PSP_BTN_RIGHT_BIT)) {
        x = 0; state->velocity_x = 0;
    }
    if (input->buttons & (NK_PSP_BTN_UP_BIT | NK_PSP_BTN_DOWN_BIT)) {
        y = 0; state->velocity_y = 0;
    }
    out->camera_seconds_x = response(x, &state->velocity_x, seconds, config.smoothing_seconds);
    out->camera_seconds_y = response(y, &state->velocity_y, seconds, config.smoothing_seconds);
    out->camera_x = out->camera_seconds_x / seconds;
    out->camera_y = out->camera_seconds_y / seconds;
    if (out->camera_x < 0) out->camera_dpad |= NK_PSP_BTN_LEFT_BIT;
    if (out->camera_x > 0) out->camera_dpad |= NK_PSP_BTN_RIGHT_BIT;
    if (out->camera_y < 0) out->camera_dpad |= NK_PSP_BTN_UP_BIT;
    if (out->camera_y > 0) out->camera_dpad |= NK_PSP_BTN_DOWN_BIT;
}
