/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Unlinked prototype core. No guest memory, projection, target eligibility or
 * command replacement is invented here; those require the original game adapter. */
#include "hybrid_aim.h"
#include <math.h>
#include <string.h>

static double clamp(double x,double low,double high) {
    return x<low ? low : x>high ? high : x;
}

void uk_hybrid_defaults(UkHybridConfig *config) {
    if (!config) return;
    *config=(UkHybridConfig){.half_width=480.0/272.0,.half_height=1.0,
        .speed=1.2,.response_seconds=0.04,.snap_seconds=0.025,
        .snap_radius=0.12,.release_radius=0.20};
}

bool uk_hybrid_validate(UkHybridConfig *config) {
    if (!config) return false;
    UkHybridConfig defaults;uk_hybrid_defaults(&defaults);
    bool valid=true;
#define FIELD(name,low,high) do { \
    if (!isfinite(config->name) || config->name<(low) || config->name>(high)) { \
        config->name=defaults.name;valid=false; \
    } \
} while(0)
    FIELD(half_width,0.25,8.0);FIELD(half_height,0.25,8.0);
    FIELD(speed,0.05,10.0);FIELD(response_seconds,0.0,0.25);FIELD(snap_seconds,0.0,0.25);
    FIELD(snap_radius,0.01,0.5);FIELD(release_radius,0.01,1.0);
#undef FIELD
    if (config->release_radius<config->snap_radius) {
        config->release_radius=fmax(defaults.release_radius,config->snap_radius);
        valid=false;
    }
    return valid;
}

void uk_hybrid_reset(UkHybridState *state) {
    if (state) memset(state,0,sizeof(*state));
}

static double integrate(double target,double *velocity,double dt,double tau) {
    if (tau==0) { *velocity=target;return target*dt; }
    double decay=exp(-dt/tau);
    double displacement=target*dt+(*velocity-target)*tau*(1.0-decay);
    *velocity=target+(*velocity-target)*decay;
    return displacement;
}

static bool target_valid(const UkHybridTarget *t,const UkHybridConfig *c) {
    return t->key && t->eligible && t->visible && isfinite(t->x) && isfinite(t->y) &&
        isfinite(t->depth) && t->depth>0 && fabs(t->x)<=c->half_width && fabs(t->y)<=c->half_height;
}

bool uk_hybrid_step(const UkHybridConfig *requested,UkHybridState *state,
    const UkHybridInput *input,const UkHybridTarget *targets,size_t count,
    double seconds,UkHybridOutput *out) {
    if (!out) return false;
    *out=(UkHybridOutput){0};
    if (!state || !input || !requested) return false;
    if (count>UK_HYBRID_MAX_TARGETS || (count && !targets) ||
        !isfinite(input->x) || !isfinite(input->y)) {
        uk_hybrid_reset(state);state->wait_for_neutral=true;
        return false; /* Adapter must use its declared original-input fallback. */
    }
    UkHybridConfig config=*requested;(void)uk_hybrid_validate(&config);
    if (!config.enabled) { uk_hybrid_reset(state);return true; }
    if (input->interface_claimed) {
        uk_hybrid_reset(state);state->wait_for_neutral=true;
        return true;
    }
    double radius=hypot(input->x,input->y);
    bool neutral=radius<=1e-6;
    if (neutral) state->wait_for_neutral=false;
    if (!input->guidance_owned || state->wait_for_neutral) {
        bool rearm=state->wait_for_neutral;
        uk_hybrid_reset(state);state->wait_for_neutral=rearm;
        return true;
    }
    if (!state->active) { uk_hybrid_reset(state);state->active=true; }
    double x=input->x/fmax(1.0,radius),y=input->y/fmax(1.0,radius);
    double dt=seconds;
    if (!isfinite(dt) || dt<=0 || dt>0.1) {
        dt=0;state->velocity_x=state->velocity_y=0;out->timing_stall=true;
    }
    const UkHybridTarget *locked=NULL;
    for (size_t i=0;i<count;i++) {
        if (target_valid(&targets[i],&config) && targets[i].key==state->target) {
            locked=&targets[i];break;
        }
    }
    if (state->target && !locked) {
        state->free_x=state->display_x;state->free_y=state->display_y;
        state->target=0; /* No stale lock after occlusion, removal or generation change. */
    }
    if (locked && neutral) {
        state->free_x+=locked->x-state->target_x;
        state->free_y+=locked->y-state->target_y;
    }
    if (neutral) state->velocity_x=state->velocity_y=0;
    if (dt>0) {
        state->free_x+=integrate(x,&state->velocity_x,dt,config.response_seconds)*config.speed;
        state->free_y+=integrate(y,&state->velocity_y,dt,config.response_seconds)*config.speed;
    }
    state->free_x=clamp(state->free_x,-config.half_width,config.half_width);
    state->free_y=clamp(state->free_y,-config.half_height,config.half_height);
    if (locked && hypot(locked->x-state->free_x,locked->y-state->free_y)>config.release_radius) {
        locked=NULL;state->target=0;
    }
    if (!locked) {
        double best=config.snap_radius*config.snap_radius;
        for (size_t i=0;i<count;i++) {
            const UkHybridTarget *t=&targets[i];
            if (!target_valid(t,&config)) continue;
            double dx=t->x-state->free_x,dy=t->y-state->free_y,distance=dx*dx+dy*dy;
            if (distance<best || (distance==best && (!locked || t->key<locked->key))) {
                best=distance;locked=t;
            }
        }
    }
    state->target=locked ? locked->key : 0;
    if (locked) {
        double blend=config.snap_seconds==0 ? 1 : 1.0-exp(-dt/config.snap_seconds);
        state->display_x+=(locked->x-state->display_x)*blend;
        state->display_y+=(locked->y-state->display_y)*blend;
        state->target_x=locked->x;state->target_y=locked->y;
    } else {
        state->display_x=state->free_x;state->display_y=state->free_y;
    }
    out->active=true;out->target=state->target;
    out->x=state->display_x;out->y=state->display_y;
    out->free_x=state->free_x;out->free_y=state->free_y;
    return true;
}
