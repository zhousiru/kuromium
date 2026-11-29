// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_GPU_PROFILES_H_
#define COMPONENTS_KUROMIUM_GPU_PROFILES_H_

#include <cstdint>
#include <string>
#include <vector>

#include "components/kuromium/kuromium_export.h"

namespace kuromium {

struct KUROMIUM_EXPORT GpuProfile {
  uint32_t id;
  const char* name;
  const char* os_family;  // "Windows", "macOS", "Linux"
  const char* webgl_vendor;
  const char* webgl_renderer;
  const char* webgpu_vendor;
  const char* webgpu_architecture;
  const char* webgpu_device;
  const char* webgpu_description;

  // Core WebGL numeric parameters (Fortress --uxr-webgl-fullparams parity).
  int32_t max_texture_size;
  int32_t max_cube_map_texture_size;
  int32_t max_renderbuffer_size;
  int32_t max_viewport_dim;
  int32_t max_vertex_attribs;
  int32_t max_vertex_uniform_vectors;
  int32_t max_varying_vectors;
  int32_t max_fragment_uniform_vectors;
  int32_t max_vertex_texture_image_units;
  int32_t max_texture_image_units;
  int32_t max_combined_texture_image_units;
  int32_t max_3d_texture_size;
  int32_t max_array_texture_layers;
  int32_t max_samples;
  int32_t max_color_attachments;
  int32_t max_draw_buffers;
  int32_t max_uniform_buffer_bindings;
  float aliased_line_width_min;
  float aliased_line_width_max;
  float aliased_point_size_min;
  float aliased_point_size_max;
  float max_texture_max_anisotropy;

  // WebGPU limits alignment.
  uint32_t webgpu_max_texture_dimension_2d;
  uint32_t webgpu_max_bind_groups;
  uint64_t webgpu_max_buffer_size;
  uint32_t webgpu_subgroup_min_size;
  uint32_t webgpu_subgroup_max_size;
};

KUROMIUM_EXPORT const GpuProfile& GetGpuProfile(uint32_t profile_id);
KUROMIUM_EXPORT uint32_t SelectGpuProfileForOsAndSeed(const std::string& os_family,
                                                     uint64_t seed);
KUROMIUM_EXPORT std::vector<std::string> GetWebGlExtensionsForProfile(
    uint32_t profile_id,
    bool is_webgl2);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_GPU_PROFILES_H_
