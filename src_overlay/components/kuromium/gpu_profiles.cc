// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/gpu_profiles.h"

#include <array>

#include "base/no_destructor.h"

namespace kuromium {

namespace {

bool ArchIn(std::string_view arch, std::initializer_list<std::string_view> set) {
  for (std::string_view a : set) {
    if (arch == a) {
      return true;
    }
  }
  return false;
}

}  // namespace

GpuProfile GetGpuProfile(const KuromiumPersona& p) {
  const auto vendor = static_cast<GpuVendor>(p.gpu_vendor);
  const std::string_view arch = p.WebgpuArchitecture();
  const bool nvidia = vendor == GpuVendor::kNvidia;
  const bool amd = vendor == GpuVendor::kAmd;
  const bool intel = vendor == GpuVendor::kIntel;

  GpuProfile g{};
  // ANGLE D3D11 GenerateCaps() for D3D_FEATURE_LEVEL_11_0/11_1 (every GPU in the
  // catalog). Values verified against real Chrome 158 / RTX 5080.
  g.max_texture_size = 16384;
  g.max_cube_map_texture_size = 16384;
  g.max_renderbuffer_size = 16384;
  g.max_viewport_dim = 32767;
  g.max_vertex_attribs = 16;
  // features.skipVSConstantRegisterZero is enabled only for NVIDIA
  // (renderer11_utils.cpp: ANGLE_FEATURE_CONDITION(..., isNvidia)).
  g.max_vertex_uniform_vectors = nvidia ? 4095 : 4096;
  g.max_vertex_uniform_components = g.max_vertex_uniform_vectors * 4;
  // + 12 uniform blocks * 64KiB / 4 bytes.
  g.max_combined_vertex_uniform_components =
      g.max_vertex_uniform_components + 12 * 65536 / 4;
  g.max_varying_vectors = 30;
  g.max_fragment_uniform_vectors = 1024;
  g.max_vertex_texture_image_units = 16;
  g.max_texture_image_units = 16;
  g.max_combined_texture_image_units = 32;
  g.max_3d_texture_size = 2048;
  g.max_array_texture_layers = 2048;
  g.max_samples = 8;  // 8x MSAA on RGBA8/D24S8 is universal on D3D11 desktop GPUs.
  g.max_color_attachments = 8;
  g.max_draw_buffers = 8;
  g.max_uniform_buffer_bindings = 24;
  g.max_transform_feedback_interleaved_components = 120;
  g.aliased_line_width_min = 1.0f;
  g.aliased_line_width_max = 1.0f;
  g.aliased_point_size_min = 1.0f;
  g.aliased_point_size_max = 1024.0f;
  g.max_texture_max_anisotropy = 16.0f;

  // WebGPU (Dawn D3D12 after Chrome limit tiers): identical for every D3D12
  // resource-binding-tier-3 GPU in the catalog; adapter-specific values live in
  // GetWindowsWebGpuLimits().
  g.webgpu_max_texture_dimension_2d = 16384;
  g.webgpu_max_bind_groups = 4;
  g.webgpu_max_buffer_size = 2147483648ULL;
  if (nvidia) {
    g.webgpu_subgroup_min_size = 32;
    g.webgpu_subgroup_max_size = 32;
  } else if (amd) {
    const bool gcn = ArchIn(arch, {"gcn-4", "gcn-5"});
    g.webgpu_subgroup_min_size = gcn ? 64 : 32;
    g.webgpu_subgroup_max_size = 64;
  } else {
    g.webgpu_subgroup_min_size = 8;
    g.webgpu_subgroup_max_size = intel ? 32 : 32;
  }
  // Native 16-bit shader ops (SM 6.2): NVIDIA Turing+, AMD GCN5+, Intel Gen9+.
  g.webgpu_shader_f16 =
      (nvidia && !ArchIn(arch, {"maxwell", "pascal"})) ||
      (amd && !ArchIn(arch, {"gcn-4"})) || intel;
  // 64-bit typed atomics: NVIDIA Turing+, AMD RDNA2+, Intel Xe-LPG+.
  g.webgpu_atomic_vec2u_min_max =
      (nvidia && !ArchIn(arch, {"maxwell", "pascal"})) ||
      (amd && ArchIn(arch, {"rdna-2", "rdna-3", "rdna-4"})) ||
      (intel && ArchIn(arch, {"xe-lpg", "xe-2lpg", "xe-2hpg"}));
  // SV_PrimitiveID in pixel shaders is universal on D3D12 FL11+.
  g.webgpu_primitive_index = true;

  // Media engines (D3D11 video decode) by architecture generation.
  g.hw_h264_decode = true;
  g.hw_vp9_decode = !(nvidia && ArchIn(arch, {"maxwell"})) &&
                    !(amd && ArchIn(arch, {"gcn-4"}));
  g.hw_hevc_decode = true;  // Intel Gen9+, NVIDIA GM206/Pascal+, AMD Polaris+.
  g.hw_av1_decode = (nvidia && ArchIn(arch, {"ampere", "lovelace", "blackwell"})) ||
                    (amd && ArchIn(arch, {"rdna-2", "rdna-3", "rdna-4"})) ||
                    (intel && ArchIn(arch, {"gen-12lp", "gen-12hp", "xe-lpg",
                                            "xe-2lpg", "xe-2hpg"}));
  return g;
}

bool IsHardwareVideoDecode(const KuromiumPersona& persona,
                           std::string_view codec,
                           int width,
                           int height) {
  const GpuProfile g = GetGpuProfile(persona);
  const int64_t area = static_cast<int64_t>(width) * height;
  if (width <= 0 || height <= 0) return false;
  if (codec == "h264") return g.hw_h264_decode && area <= 4096LL * 2304;
  const bool fits_8k = area <= 8192LL * 4352;
  if (codec == "hevc") return g.hw_hevc_decode && fits_8k;
  if (codec == "vp9") return g.hw_vp9_decode && fits_8k;
  if (codec == "av1") return g.hw_av1_decode && fits_8k;
  return false;
}

std::vector<std::string> GetWebGlExtensionsForProfile(const KuromiumPersona& p,
                                                      bool is_webgl2) {
  // Extension lists captured from real Windows Chrome 158 (ANGLE D3D11).
  // The hook intersects with backend support, so names SwiftShader cannot
  // deliver are never exposed.
  if (is_webgl2) {
    return {
        "EXT_clip_control",
        "EXT_color_buffer_float",
        "EXT_color_buffer_half_float",
        "EXT_conservative_depth",
        "EXT_depth_clamp",
        "EXT_disjoint_timer_query_webgl2",
        "EXT_float_blend",
        "EXT_polygon_offset_clamp",
        "EXT_render_snorm",
        "EXT_texture_compression_bptc",
        "EXT_texture_compression_rgtc",
        "EXT_texture_filter_anisotropic",
        "EXT_texture_mirror_clamp_to_edge",
        "EXT_texture_norm16",
        "KHR_parallel_shader_compile",
        "NV_shader_noperspective_interpolation",
        "OES_draw_buffers_indexed",
        "OES_sample_variables",
        "OES_shader_multisample_interpolation",
        "OES_texture_float_linear",
        "OVR_multiview2",
        "WEBGL_blend_func_extended",
        "WEBGL_clip_cull_distance",
        "WEBGL_compressed_texture_s3tc",
        "WEBGL_compressed_texture_s3tc_srgb",
        "WEBGL_debug_renderer_info",
        "WEBGL_debug_shaders",
        "WEBGL_lose_context",
        "WEBGL_multi_draw",
        "WEBGL_polygon_mode",
        "WEBGL_provoking_vertex",
        "WEBGL_shader_pixel_local_storage",
        "WEBGL_stencil_texturing",
    };
  }
  return {
      "ANGLE_instanced_arrays",
      "EXT_blend_minmax",
      "EXT_clip_control",
      "EXT_color_buffer_half_float",
      "EXT_depth_clamp",
      "EXT_disjoint_timer_query",
      "EXT_float_blend",
      "EXT_frag_depth",
      "EXT_polygon_offset_clamp",
      "EXT_sRGB",
      "EXT_shader_texture_lod",
      "EXT_texture_compression_bptc",
      "EXT_texture_compression_rgtc",
      "EXT_texture_filter_anisotropic",
      "EXT_texture_mirror_clamp_to_edge",
      "KHR_parallel_shader_compile",
      "OES_element_index_uint",
      "OES_fbo_render_mipmap",
      "OES_standard_derivatives",
      "OES_texture_float",
      "OES_texture_float_linear",
      "OES_texture_half_float",
      "OES_texture_half_float_linear",
      "OES_vertex_array_object",
      "WEBGL_blend_func_extended",
      "WEBGL_color_buffer_float",
      "WEBGL_compressed_texture_s3tc",
      "WEBGL_compressed_texture_s3tc_srgb",
      "WEBGL_debug_renderer_info",
      "WEBGL_debug_shaders",
      "WEBGL_depth_texture",
      "WEBGL_draw_buffers",
      "WEBGL_lose_context",
      "WEBGL_multi_draw",
      "WEBGL_polygon_mode",
  };
}

bool IsWebGpuFeatureExposedOnWindows(const KuromiumPersona& p,
                                     std::string_view f) {
  const GpuProfile g = GetGpuProfile(p);
  // Features that never appear on Windows D3D12 adapters (mobile texture
  // compression, Chromium experimental features unlocked by
  // --enable-unsafe-webgpu, Vulkan/Metal-only formats).
  if (f.rfind("chromium-experimental-", 0) == 0 || f.rfind("dawn-", 0) == 0 ||
      f.rfind("texture-compression-astc", 0) == 0 ||
      f.rfind("texture-compression-etc2", 0) == 0 ||
      f == "multi-draw-indirect") {
    return false;
  }
  if (f == "shader-f16") return g.webgpu_shader_f16;
  if (f == "atomic-vec2u-min-max") return g.webgpu_atomic_vec2u_min_max;
  if (f == "primitive-index") return g.webgpu_primitive_index;
  static constexpr std::array<std::string_view, 21> kWindowsCore = {{
      "bgra8unorm-storage", "clip-distances", "core-features-and-limits",
      "depth-clip-control", "depth32float-stencil8", "dual-source-blending",
      "float32-blendable", "float32-filterable", "indirect-first-instance",
      "rg11b10ufloat-renderable", "subgroup-size-control", "subgroups",
      "texture-component-swizzle", "texture-compression-bc",
      "texture-compression-bc-sliced-3d", "texture-compression-unaligned",
      "texture-formats-tier1", "texture-formats-tier2", "timestamp-query",
      "shader-f16", "primitive-index",
  }};
  for (std::string_view core : kWindowsCore) {
    if (f == core) {
      return true;
    }
  }
  return false;
}

const std::vector<WebGpuLimit>& GetWindowsWebGpuLimits(
    const KuromiumPersona& p) {
  // Chrome 158 Windows D3D12 values after ApplyLimitTiers (RTX 5080);
  // the binding/storage tiers are the top tier on every resource-binding-tier-3
  // GPU (all catalog architectures).
  static const base::NoDestructor<std::vector<WebGpuLimit>> kLimits({
      {"maxTextureDimension1D", 16384},
      {"maxTextureDimension2D", 16384},
      {"maxTextureDimension3D", 2048},
      {"maxTextureArrayLayers", 2048},
      {"maxBindGroups", 4},
      {"maxBindGroupsPlusVertexBuffers", 24},
      {"maxBindingsPerBindGroup", 1000},
      {"maxDynamicUniformBuffersPerPipelineLayout", 10},
      {"maxDynamicStorageBuffersPerPipelineLayout", 8},
      {"maxSampledTexturesPerShaderStage", 48},
      {"maxSamplersPerShaderStage", 16},
      {"maxStorageBuffersPerShaderStage", 16},
      {"maxStorageTexturesPerShaderStage", 8},
      {"maxUniformBuffersPerShaderStage", 12},
      {"maxUniformBufferBindingSize", 65536},
      {"maxStorageBufferBindingSize", 2147483644ULL},
      {"minUniformBufferOffsetAlignment", 256},
      {"minStorageBufferOffsetAlignment", 256},
      {"maxVertexBuffers", 8},
      {"maxBufferSize", 2147483648ULL},
      {"maxVertexAttributes", 30},
      {"maxVertexBufferArrayStride", 2048},
      {"maxInterStageShaderVariables", 28},
      {"maxColorAttachments", 8},
      {"maxColorAttachmentBytesPerSample", 128},
      {"maxComputeWorkgroupStorageSize", 32768},
      {"maxComputeInvocationsPerWorkgroup", 1024},
      {"maxComputeWorkgroupSizeX", 1024},
      {"maxComputeWorkgroupSizeY", 1024},
      {"maxComputeWorkgroupSizeZ", 64},
      {"maxComputeWorkgroupsPerDimension", 65535},
      {"maxImmediateSize", 64},
      {"maxStorageBuffersInFragmentStage", 16},
      {"maxStorageTexturesInFragmentStage", 8},
      {"maxStorageBuffersInVertexStage", 16},
      {"maxStorageTexturesInVertexStage", 8},
  });
  return *kLimits;
}

}  // namespace kuromium
