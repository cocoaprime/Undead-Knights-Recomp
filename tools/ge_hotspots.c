// SPDX-License-Identifier: GPL-3.0-or-later
/* Windows-only, standalone GE replay diagnostics. Compile this file without
 * -finstrument-functions; instrument only ge.c. Never link into the game.
 * The replay executes GE on one host thread. Timings include hook overhead;
 * use these to locate work, then benchmark the uninstrumented replay. */
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "ge_shared.h"

extern void ge_decode_tex_rgba(uint32_t *out);
/* Optional narrow probe: dispatch no timers for the millions of sampler calls.
 * This instrumented, standalone replay is never a performance acceptance run. */
static int texture_probe;
static uint64_t texture_started;
static unsigned texture_calls;

#define SLOTS 16384u
#define DEPTH 4096u
typedef struct { void *fn; uint64_t calls, self, total; } Counter;
typedef struct { unsigned slot; uint64_t start, children; } Frame;
static Counter counters[SLOTS];
static Frame frames[DEPTH];
static unsigned depth, overflow;
static uint64_t frequency;
/* Instrumenting unused inline memory diagnostics retains these references;
 * ordinary ge_replay links them out. No store-context watch is enabled here. */
unsigned g_sr_store_context_count, g_sr_store_context_limit;

static uint64_t ticks(void) {
    LARGE_INTEGER value;
    QueryPerformanceCounter(&value);
    return (uint64_t)value.QuadPart;
}

static void report(void) {
    uintptr_t base = (uintptr_t)GetModuleHandleW(NULL);
    printf("NK_HOTSPOT_INFO frequency=%llu overflow=%u depth=%u overhead=included\n",
           (unsigned long long)frequency, overflow, depth);
    for (unsigned i = 0; i < SLOTS; i++) if (counters[i].fn) {
        const Counter *c = &counters[i];
        printf("NK_HOTSPOT rva=%llx calls=%llu self_ns=%llu total_ns=%llu\n",
               (unsigned long long)((uintptr_t)c->fn - base),
               (unsigned long long)c->calls,
               (unsigned long long)(c->self * 1000000000ull / frequency),
               (unsigned long long)(c->total * 1000000000ull / frequency));
    }
}

void __cyg_profile_func_enter(void *fn, void *caller) {
    (void)caller;
    if (!frequency) {
        LARGE_INTEGER value;
        QueryPerformanceFrequency(&value);
        frequency = (uint64_t)value.QuadPart;
        texture_probe = getenv("NK_HOTSPOT_TEXTURE") != NULL;
        atexit(report);
    }
    if (texture_probe) {
        if (fn == (void *)ge_decode_tex_rgba) {
            const GeState *g = ge_state_ptr();
            texture_calls++;
            printf("NK_TEXTURE_BEGIN call=%u addr=0x%08x fmt=%u w=%d h=%d stride=%u swizzle=%u\n",
                   texture_calls, g->tex_addr, g->tex_fmt, g->tex_w, g->tex_h,
                   g->tex_bufw, g->tex_swizzle);
            texture_started = ticks();
        }
        return;
    }
    unsigned slot = (unsigned)(((uintptr_t)fn >> 4) & (SLOTS - 1));
    while (counters[slot].fn && counters[slot].fn != fn)
        slot = (slot + 1) & (SLOTS - 1);
    counters[slot].fn = fn;
    counters[slot].calls++;
    if (depth >= DEPTH) { overflow++; return; }
    frames[depth++] = (Frame){slot, ticks(), 0};
}

void __cyg_profile_func_exit(void *fn, void *caller) {
    (void)fn; (void)caller;
    if (texture_probe) {
        if (fn == (void *)ge_decode_tex_rgba)
            printf("NK_TEXTURE_END call=%u ns=%llu overhead=included\n", texture_calls,
                   (unsigned long long)((ticks() - texture_started) * 1000000000ull / frequency));
        return;
    }
    uint64_t now = ticks();
    if (!depth) { overflow++; return; }
    Frame f = frames[--depth];
    uint64_t elapsed = now - f.start;
    counters[f.slot].total += elapsed;
    counters[f.slot].self += elapsed > f.children ? elapsed - f.children : 0;
    if (depth) frames[depth - 1].children += elapsed;
}
