/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Project-authored synthetic tests of the pinned production input abstractions.
 * No game addresses, game state, assets or substituted input implementation. */
#include "nk_input_profile.h"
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

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "analog")) return analog();
    if (!strcmp(argv[1], "logical-l")) return logical_l();
    if (!strcmp(argv[1], "dpad")) return dpad();
    if (!strcmp(argv[1], "arbitration")) return arbitration();
    if (!strcmp(argv[1], "interface-gate")) return interface_gate();
    return 2;
}
