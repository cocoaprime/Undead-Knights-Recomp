/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Project-authored synthetic tests of the pinned production input abstractions.
 * No game addresses, game state, assets or substituted input implementation. */
#include "nk_input_profile.h"
#include "camera_controls.h"
#include "camera_bridge.h"
#include "camera_guidance.h"
#include "hybrid_aim.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #test); return 1; \
} } while (0)

static int analog(void) {
    NkInputProfile profile;
    int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    uint8_t x = 0, y = 0;
    nk_input_profile_init_default(&profile);
    nk_input_profile_eval_analog(&profile, axes, &x, &y);
    CHECK(x == 128 && y == 128);
    axes[NK_HOST_AXIS_RIGHTX] = -32768;
    axes[NK_HOST_AXIS_RIGHTY] = 32767;
    nk_input_profile_eval_analog(&profile, axes, &x, &y);
    CHECK(x == 128 && y == 128); /* Default right stick is unassigned. */
    axes[NK_HOST_AXIS_LEFTX] = 32767;
    axes[NK_HOST_AXIS_LEFTY] = -32768;
    nk_input_profile_eval_analog(&profile, axes, &x, &y);
    CHECK(x == 255 && y == 0); /* Opposing right stick cannot change left input. */
    axes[NK_HOST_AXIS_LEFTX] = 16384;
    axes[NK_HOST_AXIS_LEFTY] = -16384;
    nk_input_profile_eval_analog(&profile, axes, &x, &y);
    CHECK(x > 128 && x < 255 && y > 0 && y < 128); /* Proportional, not digital. */
    axes[NK_HOST_AXIS_LEFTX] = NK_INPUT_DEFAULT_DEADZONE_INNER;
    axes[NK_HOST_AXIS_LEFTY] = -NK_INPUT_DEFAULT_DEADZONE_INNER;
    nk_input_profile_eval_analog(&profile, axes, &x, &y);
    CHECK(x == 128 && y == 128);
    profile.axes[NK_PSP_AXIS_ANALOG_X].host_axis = NK_HOST_AXIS_RIGHTX;
    profile.axes[NK_PSP_AXIS_ANALOG_Y].host_axis = NK_HOST_AXIS_RIGHTY;
    nk_input_profile_eval_analog(&profile, axes, &x, &y);
    CHECK(x == 0 && y == 255); /* Remapping selects the shared guest pair. */
    puts("PASS analog: one guest pair; proportional left; remappable axes; dead zone");
    return 0;
}

static int logical_l(void) {
    NkInputProfile profile;
    bool buttons[NK_HOST_BUTTON_COUNT] = {false};
    int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    bool keys[NK_HOST_KEY_LIMIT] = {false};
    nk_input_profile_init_default(&profile);
    buttons[NK_HOST_BUTTON_LEFT_SHOULDER] = true;
    CHECK(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_LTRIGGER_BIT);
    buttons[NK_HOST_BUTTON_LEFT_SHOULDER] = false;
    axes[NK_HOST_AXIS_LEFT_TRIGGER] = profile.trigger_threshold;
    CHECK(!(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_LTRIGGER_BIT));
    axes[NK_HOST_AXIS_LEFT_TRIGGER]++;
    CHECK(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_LTRIGGER_BIT);
    axes[NK_HOST_AXIS_LEFT_TRIGGER] = 0;
    profile.psp_buttons[NK_PSP_BTN_LTRIGGER].primary.type = NK_BINDING_HOST_BUTTON;
    profile.psp_buttons[NK_PSP_BTN_LTRIGGER].primary.index = NK_HOST_BUTTON_EAST;
    profile.psp_buttons[NK_PSP_BTN_LTRIGGER].secondary.type = NK_BINDING_NONE;
    buttons[NK_HOST_BUTTON_LEFT_SHOULDER] = true;
    CHECK(!(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_LTRIGGER_BIT));
    buttons[NK_HOST_BUTTON_EAST] = true;
    CHECK(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_LTRIGGER_BIT);
    profile.psp_keys[NK_PSP_BTN_LTRIGGER].primary = nk_host_key_from_name("q");
    keys[profile.psp_keys[NK_PSP_BTN_LTRIGGER].primary] = true;
    CHECK(nk_input_profile_eval_keys(&profile, keys, NK_HOST_KEY_LIMIT) & NK_PSP_BTN_LTRIGGER_BIT);
    puts("PASS logical-l: shoulder/trigger defaults; remapped button and keyboard action");
    return 0;
}

static int logical_r(void) {
    NkInputProfile profile;
    bool buttons[NK_HOST_BUTTON_COUNT] = {false};
    int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    bool keys[NK_HOST_KEY_LIMIT] = {false};
    nk_input_profile_init_default(&profile);
    buttons[NK_HOST_BUTTON_RIGHT_SHOULDER] = true;
    CHECK(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_RTRIGGER_BIT);
    buttons[NK_HOST_BUTTON_RIGHT_SHOULDER] = false;
    axes[NK_HOST_AXIS_RIGHT_TRIGGER] = profile.trigger_threshold;
    CHECK(!(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_RTRIGGER_BIT));
    axes[NK_HOST_AXIS_RIGHT_TRIGGER]++;
    CHECK(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_RTRIGGER_BIT);
    axes[NK_HOST_AXIS_RIGHT_TRIGGER] = 0;
    profile.psp_buttons[NK_PSP_BTN_RTRIGGER].primary.type = NK_BINDING_HOST_BUTTON;
    profile.psp_buttons[NK_PSP_BTN_RTRIGGER].primary.index = NK_HOST_BUTTON_EAST;
    profile.psp_buttons[NK_PSP_BTN_RTRIGGER].secondary.type = NK_BINDING_NONE;
    buttons[NK_HOST_BUTTON_RIGHT_SHOULDER] = true;
    CHECK(!(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_RTRIGGER_BIT));
    buttons[NK_HOST_BUTTON_EAST] = true;
    CHECK(nk_input_profile_eval_buttons(&profile, buttons, axes) & NK_PSP_BTN_RTRIGGER_BIT);
    profile.psp_keys[NK_PSP_BTN_RTRIGGER].primary = nk_host_key_from_name("q");
    keys[profile.psp_keys[NK_PSP_BTN_RTRIGGER].primary] = true;
    CHECK(nk_input_profile_eval_keys(&profile, keys, NK_HOST_KEY_LIMIT) & NK_PSP_BTN_RTRIGGER_BIT);
    puts("PASS logical-r: shoulder/trigger defaults; remapped button and keyboard action");
    return 0;
}

static int dpad(void) {
    NkInputProfile profile;
    bool buttons[NK_HOST_BUTTON_COUNT] = {false};
    int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    const int host[] = {NK_HOST_BUTTON_DPAD_UP, NK_HOST_BUTTON_DPAD_RIGHT,
                        NK_HOST_BUTTON_DPAD_DOWN, NK_HOST_BUTTON_DPAD_LEFT};
    const uint32_t guest[] = {NK_PSP_BTN_UP_BIT, NK_PSP_BTN_RIGHT_BIT,
                             NK_PSP_BTN_DOWN_BIT, NK_PSP_BTN_LEFT_BIT};
    nk_input_profile_init_default(&profile);
    for (unsigned i = 0; i < 4; i++) {
        memset(buttons, 0, sizeof(buttons));
        buttons[host[i]] = true;
        axes[NK_HOST_AXIS_LEFTX] = 32767;
        axes[NK_HOST_AXIS_RIGHTX] = -32768;
        CHECK(nk_input_profile_eval_buttons(&profile, buttons, axes) == guest[i]);
    }
    puts("PASS dpad: all original directions preserved alongside opposing sticks");
    return 0;
}

static int arbitration(void) {
    NkInputProfile profile;
    NkAimState state = {0};
    bool keys[NK_HOST_KEY_LIMIT] = {false};
    uint8_t x = 190, y = 80;
    nk_input_profile_init_default(&profile);
    keys[profile.stick_keys[NK_PSP_STICK_LEFT].primary] = true;
    CHECK(nk_input_profile_eval_key_analog(&profile, keys, NK_HOST_KEY_LIMIT, &x, &y));
    CHECK(x == 0 && y == 80);
    keys[profile.stick_keys[NK_PSP_STICK_RIGHT].primary] = true;
    x = 190;
    CHECK(!nk_input_profile_eval_key_analog(&profile, keys, NK_HOST_KEY_LIMIT, &x, &y));
    CHECK(x == 190 && y == 80); /* Opposite keys keep the original analog axis. */
    CHECK(!nk_aim_apply(&profile.aim, &state, 8, 0, &x, &y));
    CHECK(x == 190 && y == 80); /* Mouse aim is off by default. */
    profile.aim.mouse = true;
    CHECK(nk_aim_apply(&profile.aim, &state, -8, 0, &x, &y));
    CHECK(x < 128 && x > 0 && y == 80); /* Moving mouse takes only its active axis. */
    x = 190;
    CHECK(!nk_aim_apply(&profile.aim, &state, 0, 0, &x, &y));
    CHECK(x == 190 && y == 80);
    puts("PASS arbitration: gamepad then active keyboard then active mouse axes");
    return 0;
}

static int interface_gate(void) {
    NkInputGate gate;
    uint32_t held = NK_PSP_BTN_LTRIGGER_BIT | NK_PSP_BTN_RIGHT_BIT, pulse = held;
    uint8_t x = 255, y = 0;
    nk_input_gate_init(&gate);
    nk_input_gate_claim(&gate);
    nk_input_gate_apply(&gate, &held, &pulse, &x, &y);
    CHECK(!held && !pulse && x == 128 && y == 128);
    nk_input_gate_release(&gate, NK_PSP_BTN_LTRIGGER_BIT, 255, 0);
    held = NK_PSP_BTN_LTRIGGER_BIT; pulse = 0; x = 255; y = 0;
    nk_input_gate_apply(&gate, &held, &pulse, &x, &y);
    CHECK(!held && x == 128 && y == 128);
    /* Even opposite deflection is hidden until actual neutral, rather than
     * leaking a held right stick as its future camera/aim role changes. */
    held = NK_PSP_BTN_LTRIGGER_BIT; x = 0; y = 255;
    nk_input_gate_apply(&gate, &held, &pulse, &x, &y);
    CHECK(!held && x == 128 && y == 128);
    held = pulse = 0; x = y = 128;
    nk_input_gate_apply(&gate, &held, &pulse, &x, &y);
    CHECK(!gate.stick_hidden && !gate.hidden);
    held = pulse = NK_PSP_BTN_LTRIGGER_BIT; x = 200; y = 100;
    nk_input_gate_apply(&gate, &held, &pulse, &x, &y);
    CHECK(held == NK_PSP_BTN_LTRIGGER_BIT && pulse == held && x == 200 && y == 100);
    for (int i = 0; i < 20; i++) {
        nk_input_gate_claim(&gate);
        nk_input_gate_release(&gate, 0, 128, 128);
    }
    CHECK(!gate.claimed && !gate.hidden && !gate.stick_hidden);
    puts("PASS interface-gate: claimed neutral; held-input suppression; release and repeat cycles");
    return 0;
}

static UkCameraInput camera_input(NkInputProfile *profile, int16_t *axes) {
    nk_input_profile_init_default(profile);
    UkCameraInput input = {0};
    input.profile = profile; input.host_axes = axes;
    input.lx = 37; input.ly = 201;
    input.focused = input.connected = input.camera_allowed = true;
    return input;
}

static int camera_response(void) {
    NkInputProfile profile;
    int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input = camera_input(&profile, axes);
    UkCameraConfig config; uk_camera_defaults(&config);
    config.enabled = true; config.smoothing_seconds = 0;
    UkCameraState state = {0}; UkCameraOutput output;
    double previous = 0;
    for (int raw = 0; raw <= 32767; raw += 127) {
        axes[NK_HOST_AXIS_RIGHTX] = (int16_t)raw;
        uk_camera_route(&config, &state, &input, 1.0/60, &output);
        CHECK(isfinite(output.camera_x) && output.camera_x >= previous);
        CHECK(output.lx == 37 && output.ly == 201 && !output.right_owns_analog);
        if ((double)raw/32767 <= config.deadzone) CHECK(output.camera_x == 0);
        previous = output.camera_x;
    }
    axes[NK_HOST_AXIS_RIGHTX] = axes[NK_HOST_AXIS_RIGHTY] = 32767;
    config.camera_sensitivity = 4;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(fabs(hypot(output.camera_x, output.camera_y)-1) < 1e-9);
    CHECK(output.camera_dpad == (NK_PSP_BTN_RIGHT_BIT | NK_PSP_BTN_DOWN_BIT));
    input.buttons = NK_PSP_BTN_LEFT_BIT | NK_PSP_BTN_UP_BIT | NK_PSP_BTN_CROSS_BIT;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.buttons == input.buttons && !output.camera_dpad);
    CHECK(output.camera_x == 0 && output.camera_y == 0);
    axes[NK_HOST_AXIS_RIGHTX] = axes[NK_HOST_AXIS_RIGHTY] = 0;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(!output.camera_dpad && state.velocity_x == 0 && state.velocity_y == 0);
    puts("PASS camera-response: radial curve, bounded diagonals, original analog/D-pad authority");
    return 0;
}

static int aim_routing(void) {
    NkInputProfile profile; int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input = camera_input(&profile, axes);
    UkCameraConfig config; uk_camera_defaults(&config); config.enabled = true;
    UkCameraState state = {0}; UkCameraOutput output;
    input.buttons = NK_PSP_BTN_RTRIGGER_BIT;
    axes[NK_HOST_AXIS_RIGHTX] = 32767;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.role == UK_STICK_IDLE && !output.camera_dpad && output.lx == input.lx);
    input.zombie_aim = true;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.role == UK_STICK_AIM && output.right_owns_analog && output.lx == 255 && output.ly == 128);
    CHECK(!output.camera_dpad && output.buttons == input.buttons);
    axes[NK_HOST_AXIS_RIGHTX] = -32768; axes[NK_HOST_AXIS_RIGHTY] = 16384;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.lx < 128 && output.ly > 128); /* Original opposite pair cannot cancel it. */
    axes[NK_HOST_AXIS_RIGHTX] = 16384; axes[NK_HOST_AXIS_RIGHTY] = 0;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.lx > 128 && output.lx < 255 && output.ly == 128);
    config.aim_sensitivity = 0.5f;
    uint8_t before = output.lx;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.lx > 128 && output.lx < before);
    axes[NK_HOST_AXIS_RIGHTX] = 0;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(!output.right_owns_analog && output.lx == input.lx && output.ly == input.ly);
    input.buttons = 0; axes[NK_HOST_AXIS_RIGHTX] = 32767;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.role == UK_STICK_IDLE && !output.right_owns_analog && !output.camera_dpad);
    puts("PASS aim-routing: explicit aim context plus logical R required; right owns pair; neutral restores original");
    return 0;
}

static int camera_shoulders(void) {
    NkInputProfile profile; int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input = camera_input(&profile, axes);
    UkCameraConfig config; uk_camera_defaults(&config); config.enabled = true;
    UkCameraState state = {0}; UkCameraOutput output;
    axes[NK_HOST_AXIS_RIGHTX] = 32767;
    input.buttons = NK_PSP_BTN_LTRIGGER_BIT;
    uk_camera_route(&config,&state,&input,1.0/60,&output);
    CHECK(output.role == UK_STICK_CAMERA && output.camera_x > 0 && !output.right_owns_analog);
    CHECK(output.buttons == input.buttons && output.lx == input.lx && output.ly == input.ly);
    input.zombie_aim = true;
    uk_camera_route(&config,&state,&input,1.0/60,&output);
    CHECK(!output.right_owns_analog && !output.camera_dpad); /* L is never guidance. */
    input.buttons |= NK_PSP_BTN_RTRIGGER_BIT;
    uk_camera_route(&config,&state,&input,1.0/60,&output);
    CHECK(output.role == UK_STICK_AIM && output.right_owns_analog && !output.camera_dpad);
    axes[NK_HOST_AXIS_RIGHTX] = 0;
    uk_camera_route(&config,&state,&input,1.0/60,&output);
    CHECK(!output.right_owns_analog && output.lx == input.lx && output.ly == input.ly);
    input.buttons = NK_PSP_BTN_LTRIGGER_BIT; input.zombie_aim = false;
    axes[NK_HOST_AXIS_RIGHTX] = 32767;
    uk_camera_route(&config,&state,&input,1.0/60,&output);
    CHECK(output.role == UK_STICK_CAMERA && output.camera_x > 0 && !output.right_owns_analog);
    puts("PASS camera-shoulders: R plus actual aim required; L preserved, both shoulders and neutral fallback");
    return 0;
}

static int camera_transitions(void) {
    NkInputProfile profile; int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input = camera_input(&profile, axes);
    UkCameraConfig config; uk_camera_defaults(&config); config.enabled = true;
    UkCameraState state = {0}; UkCameraOutput output;
    axes[NK_HOST_AXIS_RIGHTX] = 32767;
    for (int i = 0; i < 20; i++) {
        input.buttons = 0; input.zombie_aim = false;
        uk_camera_route(&config, &state, &input, 1.0/60, &output);
        CHECK(output.camera_x > 0 && !output.right_owns_analog);
        input.buttons = NK_PSP_BTN_RTRIGGER_BIT; input.zombie_aim = true;
        uk_camera_route(&config, &state, &input, 1.0/60, &output);
        CHECK(output.right_owns_analog && !output.camera_dpad && state.velocity_x == 0);
    }
    for (int event = 0; event < 3; event++) {
        input.interface_claimed = event == 0;
        input.focused = event != 1; input.connected = event != 2;
        uk_camera_route(&config, &state, &input, 1.0/60, &output);
        CHECK(output.role == UK_STICK_CAPTURED);
        if (event != 2) CHECK(!output.buttons && output.lx == 128);
        else CHECK(output.buttons == input.buttons && output.lx == input.lx && output.ly == input.ly);
        input.interface_claimed = false; input.focused = input.connected = true;
        uk_camera_route(&config, &state, &input, 1.0/60, &output);
        CHECK(!output.right_owns_analog && !output.camera_dpad);
        axes[NK_HOST_AXIS_RIGHTX] = 0;
        uk_camera_route(&config, &state, &input, 1.0/60, &output);
        axes[NK_HOST_AXIS_RIGHTX] = 32767;
        uk_camera_route(&config, &state, &input, 1.0/60, &output);
        CHECK(output.right_owns_analog);
    }
    input.buttons = 0; input.zombie_aim = false; input.camera_allowed = false;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(!output.camera_dpad && !output.right_owns_analog);
    input.camera_allowed = true;
    const double bad[] = {0, -1, 1, NAN, INFINITY};
    for (unsigned i = 0; i < sizeof(bad)/sizeof(bad[0]); i++) {
        uk_camera_route(&config, &state, &input, bad[i], &output);
        CHECK(!output.camera_dpad && !output.camera_seconds_x && state.velocity_x == 0);
    }
    input.scripted_input = true;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(!output.camera_dpad && output.lx == input.lx && !output.right_owns_analog);
    puts("PASS camera-transitions: held-stick role switches, UI/focus/reconnect neutral, restricted states, stalls");
    return 0;
}

static double camera_integral(int schedule, bool ramp) {
    NkInputProfile profile; int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input = camera_input(&profile, axes);
    UkCameraConfig config; uk_camera_defaults(&config); config.enabled = true;
    if (ramp) { config.deadzone = 0; config.exponent = 1; }
    UkCameraState state = {0}; UkCameraOutput output;
    axes[NK_HOST_AXIS_RIGHTX] = 32767;
    const double jitter[] = {.007,.011,.019,.033,.009};
    double time = 0, total = 0; int step = 0;
    while (time < 5) {
        double dt = schedule ? 1.0/schedule : jitter[step++ % 5];
        if (dt > 5-time) dt = 5-time;
        if (ramp) axes[NK_HOST_AXIS_RIGHTX] = (int16_t)lround(32767*time/5);
        uk_camera_route(&config, &state, &input, dt, &output);
        total += output.camera_seconds_x; time += dt;
    }
    return total;
}

static int camera_cadence(void) {
    UkCameraConfig config; uk_camera_defaults(&config);
    const double tau = config.smoothing_seconds;
    const double expected = 5 - tau*(1-exp(-5/tau));
    const int schedules[] = {30,60,120,0};
    const double ramp_reference = camera_integral(2000, true);
    for (unsigned i = 0; i < sizeof(schedules)/sizeof(schedules[0]); i++) {
        const double constant = camera_integral(schedules[i], false);
        const double ramp = camera_integral(schedules[i], true);
        const double relative_error = fabs(ramp-ramp_reference) / ramp_reference;
        printf("METRIC schedule=%d constant=%.12f ramp=%.12f ramp_relative_error=%.12g\n",
               schedules[i], constant, ramp, relative_error);
        CHECK(fabs(constant-expected) < 1e-10);
        CHECK(relative_error < .01);
    }
    puts("PASS camera-cadence: analytic constant and1%-bounded ramp at30/60/120 and jittered schedules");
    return 0;
}

static int camera_config(void) {
    UkCameraConfig config; uk_camera_defaults(&config);
    CHECK(uk_camera_validate(&config) && !config.enabled);
    config.deadzone = NAN; config.exponent = INFINITY;
    config.camera_sensitivity = -1; config.aim_sensitivity = 0;
    config.smoothing_seconds = 100; config.x.min_val = config.x.rest;
    CHECK(!uk_camera_validate(&config) && uk_camera_validate(&config));
    NkInputProfile profile; int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input = camera_input(&profile, axes);
    UkCameraState state = {0}; UkCameraOutput output;
    config.enabled = true; config.x.rest = 1000;
    config.x.min_val = -20000; config.x.max_val = 20000;
    axes[NK_HOST_AXIS_RIGHTX] = 1000;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(!output.camera_dpad && output.camera_x == 0);
    config.x.inverted = true; axes[NK_HOST_AXIS_RIGHTX] = 20000;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.camera_x < 0 && output.camera_dpad == NK_PSP_BTN_LEFT_BIT);
    puts("PASS camera-config: defaults, finite bounds, calibrated neutral and inversion");
    return 0;
}

static int camera_remap(void) {
    NkInputProfile profile; int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input = camera_input(&profile, axes);
    UkCameraConfig config; uk_camera_defaults(&config); config.enabled = true;
    UkCameraState state = {0}; UkCameraOutput output;
    bool host[NK_HOST_BUTTON_COUNT] = {false};
    profile.psp_buttons[NK_PSP_BTN_RTRIGGER].primary.index = NK_HOST_BUTTON_EAST;
    profile.psp_buttons[NK_PSP_BTN_RTRIGGER].secondary.type = NK_BINDING_NONE;
    host[NK_HOST_BUTTON_EAST] = true;
    input.buttons = nk_input_profile_eval_buttons(&profile, host, axes);
    input.zombie_aim = true; axes[NK_HOST_AXIS_RIGHTX] = 32767;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.right_owns_analog && output.lx == 255);
    profile.axes[NK_PSP_AXIS_ANALOG_X].host_axis = NK_HOST_AXIS_RIGHTX;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(!output.right_owns_analog && output.lx == input.lx && !output.camera_dpad);
    puts("PASS camera-remap: logical mapped R works; original analog remap cannot be double-owned");
    return 0;
}

static int camera_gate(void) {
    NkInputProfile profile; int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input = camera_input(&profile, axes);
    UkCameraConfig config; uk_camera_defaults(&config); config.enabled = true;
    UkCameraState state = {0}; UkCameraOutput output;
    NkInputGate gate; nk_input_gate_init(&gate); nk_input_gate_claim(&gate);
    input.buttons = NK_PSP_BTN_RTRIGGER_BIT; input.zombie_aim = true;
    input.interface_claimed = true; axes[NK_HOST_AXIS_RIGHTX] = 32767;
    uint32_t pulse = 0;
    nk_input_gate_apply(&gate, &input.buttons, &pulse, &input.lx, &input.ly);
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(!output.buttons && !output.right_owns_analog);
    nk_input_gate_release(&gate, NK_PSP_BTN_RTRIGGER_BIT, 128, 128);
    input.interface_claimed = false;
    input.buttons = NK_PSP_BTN_RTRIGGER_BIT; input.lx = input.ly = 128;
    nk_input_gate_apply(&gate, &input.buttons, &pulse, &input.lx, &input.ly);
    axes[NK_HOST_AXIS_RIGHTX] = 0;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(!output.buttons && !output.right_owns_analog && !state.wait_for_neutral);
    axes[NK_HOST_AXIS_RIGHTX] = 32767;
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(!output.right_owns_analog && !output.camera_dpad); /* Still-hidden held R. */
    input.buttons = 0;
    nk_input_gate_apply(&gate, &input.buttons, &pulse, &input.lx, &input.ly);
    input.buttons = pulse = NK_PSP_BTN_RTRIGGER_BIT;
    nk_input_gate_apply(&gate, &input.buttons, &pulse, &input.lx, &input.ly);
    uk_camera_route(&config, &state, &input, 1.0/60, &output);
    CHECK(output.right_owns_analog && output.buttons == NK_PSP_BTN_RTRIGGER_BIT);
    puts("PASS camera-gate: original post-ESC R suppression remains authoritative");
    return 0;
}

static int guidance_scopes(void) {
    UkGuidanceScope scope = {0};
    UkGuidanceToken outer = uk_guidance_enter(&scope,123,true);
    CHECK(scope.active && scope.owner==123);
    UkGuidanceToken invalid = uk_guidance_enter(&scope,456,false);
    CHECK(!scope.active);
    uk_guidance_leave(&scope,invalid);
    CHECK(scope.active && scope.owner==123);
    UkGuidanceToken nested = uk_guidance_enter(&scope,456,true);
    CHECK(scope.active && scope.owner==456);
    uk_guidance_leave(&scope,nested);
    CHECK(scope.active && scope.owner==123);
    uk_guidance_invalidate(&scope); /* ESC/focus loss during a suspended body. */
    uk_guidance_leave(&scope,outer);
    CHECK(!scope.active && !scope.owner);
    UkGuidanceToken fresh=uk_guidance_enter(&scope,789,true);
    uk_guidance_leave(&scope,outer); /* Stale token cannot resurrect its owner. */
    CHECK(!scope.active);
    uk_guidance_leave(&scope,fresh);
    CHECK(!scope.active);
    puts("PASS guidance-scopes: nested ownership, invalid scopes, capture and stale-return cleanup");
    return 0;
}

static int guidance_routing(void) {
    NkInputProfile profile; int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input=camera_input(&profile,axes);
    UkCameraConfig config; uk_camera_defaults(&config); config.enabled=true;
    UkCameraState response={0}; UkGuidanceScope scope={0};
    float result=3.5f;
    input.buttons=NK_PSP_BTN_RTRIGGER_BIT;
    axes[NK_HOST_AXIS_RIGHTX]=32767;
    CHECK(!uk_guidance_axis(&scope,&config,&response,&input,true,&result) && result==3.5f);
    UkGuidanceToken token=uk_guidance_enter(&scope,123,true);
    CHECK(uk_guidance_axis(&scope,&config,&response,&input,true,&result) && result==1);
    axes[NK_HOST_AXIS_RIGHTX]=-32768;
    CHECK(uk_guidance_axis(&scope,&config,&response,&input,true,&result) && result==-1);
    /* Small nonzero input survives the normalized-consumer seam; converting it
     * back to PSP bytes and running the original normalizer would lose it. */
    axes[NK_HOST_AXIS_RIGHTX]=6000;
    CHECK(uk_guidance_axis(&scope,&config,&response,&input,true,&result) && result>0 && result<0.05f);
    float before=result; config.aim_sensitivity=0.5f;
    CHECK(uk_guidance_axis(&scope,&config,&response,&input,true,&result) && fabsf(result-before*0.5f)<1e-6f);
    axes[NK_HOST_AXIS_RIGHTX]=0; result=3.5f;
    CHECK(!uk_guidance_axis(&scope,&config,&response,&input,true,&result) && result==3.5f);
    axes[NK_HOST_AXIS_RIGHTY]=32767;
    CHECK(uk_guidance_axis(&scope,&config,&response,&input,true,&result) && result==0);
    CHECK(uk_guidance_axis(&scope,&config,&response,&input,false,&result) && result>0);
    /* Whole pair: right Y-only cannot accidentally retain opposing left X. */
    axes[NK_HOST_AXIS_RIGHTY]=0; axes[NK_HOST_AXIS_RIGHTX]=32767;
    input.buttons=NK_PSP_BTN_LTRIGGER_BIT; result=3.5f;
    CHECK(!uk_guidance_axis(&scope,&config,&response,&input,true,&result) && result==3.5f);
    input.buttons|=NK_PSP_BTN_RTRIGGER_BIT;
    CHECK(uk_guidance_axis(&scope,&config,&response,&input,true,&result));
    profile.axes[NK_PSP_AXIS_ANALOG_X].host_axis=NK_HOST_AXIS_RIGHTX; result=3.5f;
    CHECK(!uk_guidance_axis(&scope,&config,&response,&input,true,&result) && result==3.5f);
    uk_guidance_leave(&scope,token);
    CHECK(!scope.active && !uk_guidance_axis(&scope,&config,&response,&input,true,&result));
    puts("PASS guidance-routing: original-result fallback, normalized proportional pair, R/L distinction and remapping");
    return 0;
}

static int guidance_capture(void) {
    NkInputProfile profile; int16_t axes[NK_HOST_AXIS_COUNT] = {0};
    UkCameraInput input=camera_input(&profile,axes);
    UkCameraConfig config; uk_camera_defaults(&config); config.enabled=true;
    UkCameraState response={0}; UkGuidanceScope scope={0};
    float result=0;
    axes[NK_HOST_AXIS_RIGHTX]=32767;
    uk_camera_route(&config,&response,&input,1.0/60,&(UkCameraOutput){0});
    input.buttons=NK_PSP_BTN_RTRIGGER_BIT;
    UkGuidanceToken token=uk_guidance_enter(&scope,123,true);
    CHECK(uk_guidance_axis(&scope,&config,&response,&input,true,&result)); /* Already deflected entering R. */
    input.interface_claimed=true;
    CHECK(!uk_guidance_axis(&scope,&config,&response,&input,true,&result) && response.wait_for_neutral);
    uk_guidance_invalidate(&scope); uk_guidance_leave(&scope,token);
    input.interface_claimed=false; token=uk_guidance_enter(&scope,123,true);
    CHECK(!uk_guidance_axis(&scope,&config,&response,&input,true,&result));
    axes[NK_HOST_AXIS_RIGHTX]=0;
    CHECK(!uk_guidance_axis(&scope,&config,&response,&input,true,&result) && !response.wait_for_neutral);
    axes[NK_HOST_AXIS_RIGHTX]=32767;
    CHECK(uk_guidance_axis(&scope,&config,&response,&input,true,&result));
    input.scripted_input=true;
    CHECK(!uk_guidance_axis(&scope,&config,&response,&input,true,&result));
    input.scripted_input=false; config.enabled=false;
    CHECK(!uk_guidance_axis(&scope,&config,&response,&input,true,&result));
    uk_guidance_leave(&scope,token);
    puts("PASS guidance-capture: shared response, deflected transitions, neutral rearm, scripts and original mode");
    return 0;
}

static int hybrid_free(void) {
    UkHybridConfig config;uk_hybrid_defaults(&config);
    UkHybridState state={0};UkHybridOutput out;
    UkHybridInput input={.x=0.4,.y=-0.8,.guidance_owned=true};
    CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,1.0/60,&out) && !out.active);
    config.enabled=true;
    for (int i=0;i<10;i++) CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,1.0/60,&out));
    CHECK(out.active && !out.target && out.x>0 && out.y<0);
    CHECK(fabs(out.y/out.x+2)<1e-10);
    input.x=input.y=0;double x=out.x,y=out.y;
    CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,1.0/60,&out));
    CHECK(out.x==x && out.y==y); /* No drift after neutral release. */
    input.interface_claimed=true;
    CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,1.0/60,&out) && !out.active);
    input.interface_claimed=false;input.y=1;
    CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,1.0/60,&out) && !out.active);
    input.y=0;
    CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,1.0/60,&out) && out.active);
    input.y=1;
    CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,1.0/60,&out) && out.y>0);
    input.guidance_owned=false;
    CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,1.0/60,&out) && !out.active && !state.target);
    puts("PASS hybrid-free: two-axis free motion, neutral stop, mode exit and capture rearm (unlinked prototype)");
    return 0;
}

static int hybrid_snap(void) {
    UkHybridConfig config;uk_hybrid_defaults(&config);config.enabled=true;
    UkHybridState state={0};UkHybridOutput out;UkHybridInput input={.guidance_owned=true};
    UkHybridTarget targets[]={
        {.key=10,.x=.04,.y=.03,.depth=10,.eligible=true,.visible=true},
        {.key=20,.x=.8,.y=.8,.depth=2,.eligible=true,.visible=true},
        {.key=1,.depth=2,.eligible=false,.visible=true},
        {.key=2,.depth=2,.eligible=true,.visible=false},
        {.key=3,.depth=-1,.eligible=true,.visible=true}};
    CHECK(uk_hybrid_step(&config,&state,&input,targets,5,1.0/60,&out));
    CHECK(out.target==10 && out.x>0 && out.y>0);
    input.x=.001;targets[0].x=.16;
    CHECK(uk_hybrid_step(&config,&state,&input,targets,5,1.0/60,&out) && out.target==10);
    targets[0].x=.5;
    CHECK(uk_hybrid_step(&config,&state,&input,targets,5,1.0/60,&out) && out.target==0);
    targets[0].x=0;targets[0].y=0;
    CHECK(uk_hybrid_step(&config,&state,&input,targets,5,1.0/60,&out) && out.target==10);
    targets[0].visible=false;
    CHECK(uk_hybrid_step(&config,&state,&input,targets,5,1.0/60,&out) && out.target==0);
    CHECK(!uk_hybrid_step(&config,&state,&input,targets,UK_HYBRID_MAX_TARGETS+1,1.0/60,&out));
    CHECK(!out.active && state.wait_for_neutral);
    config.speed=NAN;config.release_radius=.01;
    CHECK(!uk_hybrid_validate(&config) && isfinite(config.speed) && config.release_radius>=config.snap_radius);
    puts("PASS hybrid-snap: eligible visible forward targets only, hysteresis, target loss and bounded resources");
    return 0;
}

static int hybrid_cadence(void) {
    UkHybridConfig config;uk_hybrid_defaults(&config);config.enabled=true;config.speed=.3;
    UkHybridInput input={.x=.1,.y=-.2,.guidance_owned=true};
    for (int schedule=0;schedule<4;schedule++) {
        UkHybridState state={0};UkHybridOutput out;double elapsed=0;unsigned sample=0;
        const double jitter[]={1.0/90,1.0/45,1.0/75,1.0/50};
        while(elapsed<5) {
            double dt=schedule==3 ? jitter[sample++%4] : 1.0/(schedule==0?30:schedule==1?60:120);
            dt=fmin(dt,5-elapsed);
            CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,dt,&out));elapsed+=dt;
        }
        double integral=5-config.response_seconds*(1-exp(-5/config.response_seconds));
        CHECK(fabs(out.free_x-input.x*config.speed*integral)<1e-10);
        CHECK(fabs(out.free_y-input.y*config.speed*integral)<1e-10);
        double before=out.free_y;
        CHECK(uk_hybrid_step(&config,&state,&input,NULL,0,1,&out) && out.timing_stall && out.free_y==before);
        printf("hybrid_schedule=%d x=%.12f y=%.12f\n",schedule,out.free_x,out.free_y);
    }
    puts("PASS hybrid-cadence: exact constant response at30/60/120/jitter; stalls never integrate backlog");
    return 0;
}

static int camera_bridge(void) {
    UkCameraConfig config;
    uk_camera_defaults(&config); config.enabled = true;
    UkCameraHost host = {.epoch=1, .seconds=1, .focused=true, .connected=true, .lx=128, .ly=128};
    nk_input_profile_init_default(&host.profile);
    UkCameraBridge bridge = {0};
    const uint32_t actor=123; /* synthetic identity, never a guest address */
    uk_camera_bridge_begin(&bridge, actor);
    CHECK(!uk_camera_bridge_query(&bridge,&config,&host,actor,0,false,NK_PSP_BTN_RIGHT_BIT,0));
    host.axes[NK_HOST_AXIS_RIGHTX]=16384; host.epoch++; host.seconds+=1.0/60;
    uk_camera_bridge_begin(&bridge,actor);
    CHECK(uk_camera_bridge_query(&bridge,&config,&host,actor,0,false,NK_PSP_BTN_RIGHT_BIT,0));
    float weight=uk_camera_bridge_weight(&bridge,&host,actor,true);
    CHECK(weight>0 && weight<0.5f); /* Analog response, not digital full speed. */
    CHECK(!uk_camera_bridge_query(&bridge,&config,&host,actor,0,false,NK_PSP_BTN_LEFT_BIT,0));
    CHECK(weight==uk_camera_bridge_weight(&bridge,&host,actor,true)); /* Multiple queries integrate once. */
    CHECK(!uk_camera_bridge_query(&bridge,&config,&host,actor+1,0,false,NK_PSP_BTN_RIGHT_BIT,0));
    CHECK(uk_camera_bridge_query(&bridge,&config,&host,actor,0,false,NK_PSP_BTN_UP_BIT,7)==7);
    host.epoch++; host.seconds+=1.0/60;
    uk_camera_bridge_begin(&bridge,actor);
    CHECK(!uk_camera_bridge_query(&bridge,&config,&host,actor,NK_PSP_BTN_LEFT_BIT,false,NK_PSP_BTN_RIGHT_BIT,0));
    CHECK(uk_camera_bridge_query(&bridge,&config,&host,actor,NK_PSP_BTN_LEFT_BIT,false,NK_PSP_BTN_LEFT_BIT,1));
    CHECK(uk_camera_bridge_weight(&bridge,&host,actor,true)==1); /* Original D-pad keeps exact speed. */
    host.epoch++; host.seconds+=1.0/60;
    uk_camera_bridge_begin(&bridge,actor);
    CHECK(!uk_camera_bridge_query(&bridge,&config,&host,actor,NK_PSP_BTN_RTRIGGER_BIT,false,NK_PSP_BTN_RIGHT_BIT,0));
    CHECK(bridge.output.lx==128 && !bridge.output.right_owns_analog); /* Original aim untouched. */
    host.epoch++; host.seconds+=1.0/60;
    uk_camera_bridge_begin(&bridge,actor);
    CHECK(uk_camera_bridge_query(&bridge,&config,&host,actor,NK_PSP_BTN_LTRIGGER_BIT,false,NK_PSP_BTN_RIGHT_BIT,0));
    CHECK(bridge.output.buttons==NK_PSP_BTN_LTRIGGER_BIT && !bridge.output.right_owns_analog);
    host.epoch++; host.seconds+=1.0/60; host.claimed=true;
    uk_camera_bridge_begin(&bridge,actor);
    CHECK(!uk_camera_bridge_query(&bridge,&config,&host,actor,0,false,NK_PSP_BTN_RIGHT_BIT,0));
    CHECK(bridge.state.wait_for_neutral && uk_camera_bridge_weight(&bridge,&host,actor,true)==0);
    host.epoch++; host.seconds+=1.0/60; host.claimed=false;
    uk_camera_bridge_begin(&bridge,actor+1); /* Loading must not bypass capture rearm. */
    CHECK(!uk_camera_bridge_query(&bridge,&config,&host,actor+1,0,false,NK_PSP_BTN_RIGHT_BIT,0));
    host.epoch++; host.seconds+=1.0/60; host.axes[NK_HOST_AXIS_RIGHTX]=0;
    uk_camera_bridge_begin(&bridge,actor+1);
    CHECK(!uk_camera_bridge_query(&bridge,&config,&host,actor+1,0,false,NK_PSP_BTN_RIGHT_BIT,0));
    host.epoch++; host.seconds+=1.0/60; host.axes[NK_HOST_AXIS_RIGHTX]=32767;
    uk_camera_bridge_begin(&bridge,actor+1);
    CHECK(uk_camera_bridge_query(&bridge,&config,&host,actor+1,0,false,NK_PSP_BTN_RIGHT_BIT,0));
    host.epoch++; host.focused=false;
    CHECK(uk_camera_bridge_weight(&bridge,&host,actor+1,true)==0); /* Capture mid-invocation. */
    config.enabled=false;
    CHECK(!uk_camera_bridge_query(&bridge,&config,&host,actor+1,0,false,NK_PSP_BTN_RIGHT_BIT,0));
    puts("PASS camera-bridge: scoped analog camera, D-pad authority, original aim and capture rearm");
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "analog")) return analog();
    if (!strcmp(argv[1], "logical-l")) return logical_l();
    if (!strcmp(argv[1], "logical-r")) return logical_r();
    if (!strcmp(argv[1], "dpad")) return dpad();
    if (!strcmp(argv[1], "arbitration")) return arbitration();
    if (!strcmp(argv[1], "interface-gate")) return interface_gate();
    if (!strcmp(argv[1], "camera-response")) return camera_response();
    if (!strcmp(argv[1], "aim-routing")) return aim_routing();
    if (!strcmp(argv[1], "camera-shoulders")) return camera_shoulders();
    if (!strcmp(argv[1], "camera-transitions")) return camera_transitions();
    if (!strcmp(argv[1], "camera-cadence")) return camera_cadence();
    if (!strcmp(argv[1], "camera-config")) return camera_config();
    if (!strcmp(argv[1], "camera-remap")) return camera_remap();
    if (!strcmp(argv[1], "camera-gate")) return camera_gate();
    if (!strcmp(argv[1], "camera-bridge")) return camera_bridge();
    if (!strcmp(argv[1], "guidance-scopes")) return guidance_scopes();
    if (!strcmp(argv[1], "guidance-routing")) return guidance_routing();
    if (!strcmp(argv[1], "guidance-capture")) return guidance_capture();
    if (!strcmp(argv[1], "hybrid-free")) return hybrid_free();
    if (!strcmp(argv[1], "hybrid-snap")) return hybrid_snap();
    if (!strcmp(argv[1], "hybrid-cadence")) return hybrid_cadence();
    return 2;
}
