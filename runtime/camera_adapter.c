/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "camera_adapter.h"
/* Generated from the private, original-image/signature-bound contract. */
#include "uk_camera_sites.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static UkCameraHost host;
static UkCameraConfig config;
static bool initialized;
static bool trace;
/* Guest coroutines share the host OS thread. Keep scopes by actual guest UID
 * and CpuState, never by host TLS, and bound storage. Eviction resets response. */
typedef struct UkCameraSlot {
    CpuState *cpu;
    uint32_t uid;
    uint64_t used, lease;
    UkCameraBridge bridge;
    UkGuidanceScope guidance;
} UkCameraSlot;
static UkCameraSlot slots[16];
static uint64_t serial, next_lease;

static UkCameraSlot *current_slot(CpuState *s) {
    uint32_t uid = sched_current_uid();
    size_t oldest = 0;
    for (size_t i = 0; i < sizeof(slots)/sizeof(slots[0]); i++) {
        if (slots[i].cpu == s && slots[i].uid == uid) {
            slots[i].used = ++serial;
            return &slots[i];
        }
        if (slots[i].used < slots[oldest].used) oldest = i;
    }
    memset(&slots[oldest], 0, sizeof(slots[oldest]));
    slots[oldest].cpu = s; slots[oldest].uid = uid; slots[oldest].used = ++serial;
    slots[oldest].lease = ++next_lease;
    slots[oldest].bridge.state.wait_for_neutral = true;
    return &slots[oldest];
}

static UkCameraBridge *current(CpuState *s) {
    return &current_slot(s)->bridge;
}

void uk_camera_host_publish(const UkCameraHost *snapshot) {
    if (!initialized) {
        uk_camera_defaults(&config);
        const char *enabled = getenv("UK_CAMERA_TEST");
        config.enabled = enabled && !strcmp(enabled, "1");
        const char *diagnostics = getenv("UK_CAMERA_TRACE");
        trace = diagnostics && !strcmp(diagnostics, "1");
        initialized = true;
        fprintf(stderr, "UK_CAMERA normal=%s aim=%s settings=test-defaults\n",
                config.enabled ? "test-enabled" : "off", config.enabled ? "scoped-test" : "off");
    }
    if (snapshot) host = *snapshot;
    if (host.claimed || !host.focused || !host.connected) uk_camera_host_claim();
}

void uk_camera_host_claim(void) {
    host.claimed = true;
    for (size_t i = 0; i < sizeof(slots)/sizeof(slots[0]); i++) {
        uk_camera_reset(&slots[i].bridge.state);
        slots[i].bridge.state.wait_for_neutral = true;
        slots[i].bridge.output = (UkCameraOutput){0};
        slots[i].bridge.prepared = false;
        slots[i].bridge.epoch = 0;
        uk_guidance_invalidate(&slots[i].guidance);
    }
}

void uk_camera_title_begin(CpuState *s) {
    uk_camera_bridge_begin(current(s), s->r[4]);
}

uint32_t uk_camera_title_query(CpuState *s, uint32_t mask) {
    /* The original getter overwrites a0 with held buttons. Read its verified
     * singleton instead of mistaking that clobbered value for an object. */
    if (!sr_guest_span_readable(UK_CAMERA_PAD_GLOBAL, 4)) return s->r[2];
    uint32_t pad = MEM_R32(UK_CAMERA_PAD_GLOBAL);
    if (!pad || !sr_guest_span_readable(pad, UK_CAMERA_PAD_SPAN)) return s->r[2];
    UkCameraBridge *bridge = current(s);
    bool first = !bridge->prepared;
    uint32_t buttons = MEM_R32(pad + UK_CAMERA_BUTTONS_OFFSET);
    uint32_t result = uk_camera_bridge_query(bridge, &config, &host, s->r[16], buttons,
        MEM_R8(pad + UK_CAMERA_BLOCK_OFFSET) != 0, mask, s->r[2]);
    if (trace && first) {
        static unsigned count;
        static uint32_t previous_owner, previous_buttons, previous_dpad;
        static UkStickRole previous_role;
        if (count < 512 && (!count || previous_owner != bridge->owner ||
                previous_buttons != buttons || previous_dpad != bridge->output.camera_dpad ||
                previous_role != bridge->output.role)) {
            fprintf(stderr, "UK_CAMERA_EVENT time=%.6f uid=%u owner=0x%08x role=%d original=0x%x camera=0x%x weight=%.6f,%.6f right=%d,%d rearm=%d\n",
                host.seconds, sched_current_uid(), bridge->owner, bridge->output.role,
                buttons, bridge->output.camera_dpad, bridge->output.camera_x, bridge->output.camera_y,
                host.axes[config.x.host_axis],host.axes[config.y.host_axis],bridge->state.wait_for_neutral);
            previous_owner=bridge->owner; previous_buttons=buttons;
            previous_dpad=bridge->output.camera_dpad; previous_role=bridge->output.role; count++;
        }
    }
    return result;
}

float uk_camera_title_weight(CpuState *s, bool horizontal) {
    return uk_camera_bridge_weight(current(s), &host, s->r[16], horizontal);
}

static bool guidance_pad(uint32_t *buttons, bool *blocked) {
    if (!sr_guest_span_readable(UK_CAMERA_PAD_GLOBAL, 4)) return false;
    uint32_t pad = MEM_R32(UK_CAMERA_PAD_GLOBAL);
    if (!pad || !sr_guest_span_readable(pad, UK_CAMERA_PAD_SPAN)) return false;
    *buttons = MEM_R32(pad + UK_CAMERA_BUTTONS_OFFSET);
    *blocked = MEM_R8(pad + UK_CAMERA_BLOCK_OFFSET) != 0;
    /* A newer host capture/release gate may already have hidden held R while the
     * guest still has its previous sample. Never use that stale action to aim. */
    if (!(host.buttons & NK_PSP_BTN_RTRIGGER_BIT)) *buttons &= ~NK_PSP_BTN_RTRIGGER_BIT;
    return true;
}

static bool guidance_human(uint32_t actor, uint32_t *provider) {
    if (!actor || (actor & 3) || !sr_guest_span_readable(actor, UK_GUIDANCE_ACTOR_SPAN)) return false;
    uint32_t table = MEM_R32(actor + UK_GUIDANCE_VTABLE_OFFSET);
    if (!table || !sr_guest_span_readable(table, UK_GUIDANCE_PROVIDER_SLOT + 8)) return false;
    if (MEM_R16(table + UK_GUIDANCE_PROVIDER_SLOT) != 0 ||
        MEM_R32(table + UK_GUIDANCE_PROVIDER_SLOT + 4) != UK_GUIDANCE_PROVIDER_GETTER) return false;
    *provider = MEM_R32(actor + UK_GUIDANCE_PROVIDER_OFFSET);
    if (!*provider || (*provider & 3) ||
        !sr_guest_span_readable(*provider, UK_GUIDANCE_VTABLE_OFFSET + 4)) return false;
    table = MEM_R32(*provider + UK_GUIDANCE_VTABLE_OFFSET);
    return table == UK_GUIDANCE_HUMAN_VTABLE &&
        sr_guest_span_readable(table, UK_GUIDANCE_R_SLOT + 8) &&
        MEM_R16(table + UK_GUIDANCE_R_SLOT) == 0 &&
        MEM_R32(table + UK_GUIDANCE_R_SLOT + 4) == UK_GUIDANCE_R_HELD;
}

UkTitleGuidanceToken uk_camera_title_guidance_enter(CpuState *s) {
    UkCameraSlot *slot = current_slot(s);
    uint32_t actor = s->r[4], provider = 0, buttons = 0;
    bool blocked = true;
    bool verified = config.enabled && guidance_human(actor, &provider) && guidance_pad(&buttons, &blocked);
    UkTitleGuidanceToken token = {.lease=slot->lease, .uid=slot->uid, .slot=(unsigned)(slot-slots)};
    token.scope = uk_guidance_enter(&slot->guidance, actor, verified);
    if (trace) {
        static unsigned count;
        static uint32_t previous_actor, previous_buttons;
        static int previous_state = -1, previous_valid = -1;
        int state = verified ? (int)(int8_t)MEM_R8(actor + UK_GUIDANCE_STATE_OFFSET) : -1;
        if (count < 256 && (!count || previous_actor != actor || previous_buttons != buttons ||
                previous_state != state || previous_valid != (int)verified)) {
            fprintf(stderr, "UK_GUIDANCE_CONTEXT time=%.6f uid=%u actor=0x%08x provider=0x%08x state=%d logical=0x%x blocked=%d verified=%d\n",
                host.seconds, slot->uid, actor, provider, state, buttons, blocked, verified);
            previous_actor=actor; previous_buttons=buttons; previous_state=state;
            previous_valid=(int)verified; count++;
        }
    }
    return token;
}

void uk_camera_title_guidance_leave(CpuState *s, UkTitleGuidanceToken token) {
    if (token.slot >= sizeof(slots)/sizeof(slots[0])) return;
    UkCameraSlot *slot = &slots[token.slot];
    if (slot->cpu != s || slot->uid != token.uid || slot->lease != token.lease) return;
    uk_guidance_leave(&slot->guidance, token.scope);
}

bool uk_camera_title_guidance_axis(CpuState *s, bool horizontal, float *result) {
    UkCameraSlot *slot = current_slot(s);
    uint32_t provider = 0, buttons = 0;
    bool blocked = true;
    if (!slot->guidance.active || !guidance_human(slot->guidance.owner, &provider) ||
        !guidance_pad(&buttons, &blocked)) return false;
    UkCameraInput input = {.profile=&host.profile, .host_axes=host.axes, .buttons=buttons,
        .lx=host.lx, .ly=host.ly, .focused=host.focused, .connected=host.connected,
        .interface_claimed=host.claimed || blocked, .scripted_input=host.scripted};
    bool owns = uk_guidance_axis(&slot->guidance, &config, &slot->bridge.state, &input, horizontal, result);
    if (trace) {
        static unsigned count;
        static int previous_owns = -1, previous_bucket;
        int bucket = owns ? (int)(*result * 8) : 0;
        if (count < 256 && (count < 4 || previous_owns != (int)owns || previous_bucket != bucket)) {
            fprintf(stderr, "UK_GUIDANCE_AXIS time=%.6f uid=%u axis=%s original=%.6f chosen=%.6f right_owns=%d rearm=%d right=%d,%d\n",
                host.seconds, slot->uid, horizontal ? "x" : "y", s->f[0], owns ? *result : s->f[0],
                owns, slot->bridge.state.wait_for_neutral, host.axes[config.x.host_axis], host.axes[config.y.host_axis]);
            previous_owns=(int)owns; previous_bucket=bucket; count++;
        }
    }
    return owns;
}
