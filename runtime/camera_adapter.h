/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef UK_CAMERA_ADAPTER_H
#define UK_CAMERA_ADAPTER_H
#include "recomp.h"
#include "camera_bridge.h"
void uk_camera_host_publish(const UkCameraHost *host);
void uk_camera_host_claim(void);
void uk_camera_title_begin(CpuState *s);
uint32_t uk_camera_title_query(CpuState *s, uint32_t mask);
float uk_camera_title_weight(CpuState *s, bool horizontal);
#endif
