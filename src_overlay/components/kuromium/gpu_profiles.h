// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_GPU_PROFILES_H_
#define COMPONENTS_KUROMIUM_GPU_PROFILES_H_

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

#include "components/kuromium/kuromium_export.h"
#include "components/kuromium/persona.h"

namespace kuromium {

// GPU-dependent web surfaces are DERIVED from the persona's GPU
// (vendor + Dawn architecture + integrated flag) by the same rules Chrome uses
// on Windows, instead of being looked up in a separate per-profile table:
//   * WebGL: ANGLE D3D11 caps (renderer11_utils.cpp GenerateCaps) are fixed by
//     D3D feature level 11_x, plus vendor workarounds (NVIDIA's
//     skipVSConstantRegisterZero => MAX_VERTEX_UNIFORM_VECTORS 4095).
//   * WebGPU: Dawn D3D12 limits snapped to Chrome's limit tiers (Limits.cpp
//     ApplyLimitTiers); adapter features follow D3D12 capability of the arch.
struct KUROMIUM_EXPORT GpuProfile {
  // Core WebGL numeric parameters.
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
  int32_t max_transform_feedback_interleaved_components;
  int32_t max_vertex_uniform_components;
  int32_t max_combined_vertex_uniform_components;
  float aliased_line_width_min;
  float aliased_line_width_max;
  float aliased_point_size_min;
  float aliased_point_size_max;
  float max_texture_max_anisotropy;

  // WebGPU adapter surface.
  uint32_t webgpu_max_texture_dimension_2d;
  uint32_t webgpu_max_bind_groups;
  uint64_t webgpu_max_buffer_size;
  uint32_t webgpu_subgroup_min_size;
  uint32_t webgpu_subgroup_max_size;
  bool webgpu_shader_f16;
  bool webgpu_atomic_vec2u_min_max;
  bool webgpu_primitive_index;

  // Hardware video decode of the GPU's media engine (D3D11VideoDecoder).
  bool hw_h264_decode;
  bool hw_hevc_decode;
  bool hw_vp9_decode;
  bool hw_av1_decode;
};

KUROMIUM_EXPORT GpuProfile GetGpuProfile(const KuromiumPersona& persona);

// MediaCapabilities.decodingInfo().powerEfficient on Windows: true when the
// persona's GPU decodes |codec| ("h264", "hevc", "vp9", "av1", ...) at this
// size in hardware (Chrome's D3D11 decoder; no VP8). Feeds the same
// GPU-factories answer Chrome uses, so a non-built-in codec (HEVC) is only
// supported when hardware-decoded, exactly as on Windows.
KUROMIUM_EXPORT bool IsHardwareVideoDecode(const KuromiumPersona& persona,
                                           std::string_view codec,
                                           int width,
                                           int height);

// Real Windows Chrome (ANGLE D3D11) WebGL extension names. Hooks intersect this
// with what the running backend actually supports (never claim the unsupported).
KUROMIUM_EXPORT std::vector<std::string> GetWebGlExtensionsForProfile(
    const KuromiumPersona& persona,
    bool is_webgl2);

// WebGPU adapter features Chrome exposes on Windows D3D12 for this GPU (always
// intersected with the real adapter's features by the hook).
KUROMIUM_EXPORT bool IsWebGpuFeatureExposedOnWindows(
    const KuromiumPersona& persona,
    std::string_view feature_name);

struct KUROMIUM_EXPORT WebGpuLimit {
  const char* name;
  uint64_t value;
};
// Windows D3D12 + Chrome tier values (see Limits.cpp). Hooks report
// min(value, ...) only where the spec allows; see gpu_adapter.cc hook.
KUROMIUM_EXPORT const std::vector<WebGpuLimit>& GetWindowsWebGpuLimits(
    const KuromiumPersona& persona);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_GPU_PROFILES_H_
