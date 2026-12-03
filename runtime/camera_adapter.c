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
static struct {
    CpuState *cpu;
    uint32_t uid;
    uint64_t used;
    UkCameraBridge bridge;
} slots[16];
static uint64_t serial;

static UkCameraBridge *current(CpuState *s) {
    uint32_t uid = sched_current_uid();
    size_t oldest = 0;
    for (size_t i = 0; i < sizeof(slots)/sizeof(slots[0]); i++) {
        if (slots[i].cpu == s && slots[i].uid == uid) {
            slots[i].used = ++serial;
            return &slots[i].bridge;
        }
        if (slots[i].used < slots[oldest].used) oldest = i;
    }
    memset(&slots[oldest], 0, sizeof(slots[oldest]));
    slots[oldest].cpu = s; slots[oldest].uid = uid; slots[oldest].used = ++serial;
    slots[oldest].bridge.state.wait_for_neutral = true;
    return &slots[oldest].bridge;
}

void uk_camera_host_publish(const UkCameraHost *snapshot) {
    if (!initialized) {
        uk_camera_defaults(&config);
        const char *enabled = getenv("UK_CAMERA_TEST");
        config.enabled = enabled && !strcmp(enabled, "1");
        const char *diagnostics = getenv("UK_CAMERA_TRACE");
        trace = diagnostics && !strcmp(diagnostics, "1");
        initialized = true;
        fprintf(stderr, "UK_CAMERA normal=%s aim=original-only settings=test-defaults\n",
                config.enabled ? "test-enabled" : "off");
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
