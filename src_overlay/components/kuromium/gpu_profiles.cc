// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/gpu_profiles.h"

#include <array>

namespace kuromium {

namespace {

constexpr std::array<GpuProfile, 14> kGpuProfiles = {{
    // 0: NVIDIA GeForce RTX 3060 (Windows D3D11)
    {
        0, "nvidia_rtx_3060", "Windows",
        "Google Inc. (NVIDIA)",
        "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 (0x00002504) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "nvidia", "ampere", "0x2504", "NVIDIA GeForce RTX 3060",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 32,
    },
    // 1: NVIDIA GeForce RTX 4060 (Windows D3D11)
    {
        1, "nvidia_rtx_4060", "Windows",
        "Google Inc. (NVIDIA)",
        "ANGLE (NVIDIA, NVIDIA GeForce RTX 4060 (0x00002882) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "nvidia", "ada-lovelace", "0x2882", "NVIDIA GeForce RTX 4060",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 32,
    },
    // 2: Intel Iris Xe Graphics (Windows D3D11)
    {
        2, "intel_iris_xe", "Windows",
        "Google Inc. (Intel)",
        "ANGLE (Intel, Intel(R) Iris(R) Xe Graphics (0x00009A49) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "intel", "gen-12lp", "0x9a49", "Intel(R) Iris(R) Xe Graphics",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 1073741824ULL, 8, 32,
    },
    // 3: AMD Radeon RX 6700 XT (Windows D3D11)
    {
        3, "amd_rx_6700_xt", "Windows",
        "Google Inc. (AMD)",
        "ANGLE (AMD, AMD Radeon RX 6700 XT (0x000073DF) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "amd", "rdna-2", "0x73df", "AMD Radeon RX 6700 XT",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 64,
    },
    // 4: Apple M3 (macOS Metal)
    {
        4, "apple_m3", "macOS",
        "Google Inc. (Apple)",
        "ANGLE (Apple, ANGLE Metal Renderer: Apple M3, Unspecified Version)",
        "apple", "metal-3", "", "Apple M3",
        16384, 16384, 16384, 16384, 16, 1024, 31, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 511.0f, 16.0f,
        16384, 4, 2147483648ULL, 4, 32,
    },
    // 5: NVIDIA GeForce RTX 3060 Ti (Windows D3D11)
    {
        5, "nvidia_rtx_3060_ti", "Windows",
        "Google Inc. (NVIDIA)",
        "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Ti (0x00002489) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "nvidia", "ampere", "0x2489", "NVIDIA GeForce RTX 3060 Ti",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 32,
    },
    // 6: NVIDIA GeForce RTX 3070 (Windows D3D11)
    {
        6, "nvidia_rtx_3070", "Windows",
        "Google Inc. (NVIDIA)",
        "ANGLE (NVIDIA, NVIDIA GeForce RTX 3070 (0x00002484) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "nvidia", "ampere", "0x2484", "NVIDIA GeForce RTX 3070",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 32,
    },
    // 7: NVIDIA GeForce RTX 4070 (Windows D3D11)
    {
        7, "nvidia_rtx_4070", "Windows",
        "Google Inc. (NVIDIA)",
        "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 (0x00002786) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "nvidia", "ada-lovelace", "0x2786", "NVIDIA GeForce RTX 4070",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 32,
    },
    // 8: NVIDIA GeForce GTX 1660 SUPER (Windows D3D11)
    {
        8, "nvidia_gtx_1660_super", "Windows",
        "Google Inc. (NVIDIA)",
        "ANGLE (NVIDIA, NVIDIA GeForce GTX 1660 SUPER (0x000021C4) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "nvidia", "turing", "0x21c4", "NVIDIA GeForce GTX 1660 SUPER",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 32,
    },
    // 9: Intel UHD Graphics 770 (Windows D3D11)
    {
        9, "intel_uhd_770", "Windows",
        "Google Inc. (Intel)",
        "ANGLE (Intel, Intel(R) UHD Graphics 770 (0x00004680) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "intel", "gen-12lp", "0x4680", "Intel(R) UHD Graphics 770",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 1073741824ULL, 8, 32,
    },
    // 10: AMD Radeon RX 6600 XT (Windows D3D11)
    {
        10, "amd_rx_6600_xt", "Windows",
        "Google Inc. (AMD)",
        "ANGLE (AMD, AMD Radeon RX 6600 XT (0x000073FF) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "amd", "rdna-2", "0x73ff", "AMD Radeon RX 6600 XT",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 64,
    },
    // 11: AMD Radeon RX 7700 XT (Windows D3D11)
    {
        11, "amd_rx_7700_xt", "Windows",
        "Google Inc. (AMD)",
        "ANGLE (AMD, AMD Radeon RX 7700 XT (0x0000747E) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "amd", "rdna-3", "0x747e", "AMD Radeon RX 7700 XT",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 64,
    },
    // 12: NVIDIA GeForce RTX 4070 SUPER (Windows D3D11)
    {
        12, "nvidia_rtx_4070_super", "Windows",
        "Google Inc. (NVIDIA)",
        "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 SUPER (0x00002783) Direct3D11 vs_5_0 ps_5_0, D3D11)",
        "nvidia", "ada-lovelace", "0x2783", "NVIDIA GeForce RTX 4070 SUPER",
        16384, 16384, 16384, 32767, 16, 4096, 30, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 1024.0f, 16.0f,
        16384, 4, 2147483648ULL, 32, 32,
    },
    // 13: Apple M2 (macOS Metal)
    {
        13, "apple_m2", "macOS",
        "Google Inc. (Apple)",
        "ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)",
        "apple", "metal-3", "", "Apple M2",
        16384, 16384, 16384, 16384, 16, 1024, 31, 1024, 16, 16, 32,
        2048, 2048, 4, 8, 8, 24, 1.0f, 1.0f, 1.0f, 511.0f, 16.0f,
        16384, 4, 2147483648ULL, 4, 32,
    },
}};

}  // namespace

const GpuProfile& GetGpuProfile(uint32_t profile_id) {
  if (profile_id < kGpuProfiles.size()) {
    return kGpuProfiles[profile_id];
  }
  return kGpuProfiles[0];
}

uint32_t SelectGpuProfileForOsAndSeed(const std::string& os_family,
                                      uint64_t seed) {
  if (os_family == "macOS") {
    return (seed & 1ULL) ? 4 : 13;
  }
  // 12 realistic Windows/Linux desktop GPU profiles.
  static constexpr std::array<uint32_t, 12> kDesktopIds = {
      0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12,
  };
  return kDesktopIds[seed % kDesktopIds.size()];
}

std::vector<std::string> GetWebGlExtensionsForProfile(uint32_t profile_id,
                                                      bool is_webgl2) {
  // Match real Windows ANGLE D3D11 / macOS Metal extension sets (excluding
  // SwiftShader/Vulkan-only extensions like EXT_conservative_depth,
  // EXT_depth_clamp, EXT_polygon_offset_clamp, OES_sample_variables,
  // OES_shader_multisample_interpolation, WEBGL_polygon_mode, and
  // WEBGL_stencil_texturing).
  if (is_webgl2) {
    return {
        "EXT_clip_control",
        "EXT_color_buffer_float",
        "EXT_color_buffer_half_float",
        "EXT_disjoint_timer_query_webgl2",
        "EXT_float_blend",
        "EXT_render_snorm",
        "EXT_texture_compression_bptc",
        "EXT_texture_compression_rgtc",
        "EXT_texture_filter_anisotropic",
        "EXT_texture_norm16",
        "KHR_parallel_shader_compile",
        "OES_draw_buffers_indexed",
        "OES_texture_float_linear",
        "OVR_multiview2",
        "WEBGL_clip_cull_distance",
        "WEBGL_compressed_texture_s3tc",
        "WEBGL_compressed_texture_s3tc_srgb",
        "WEBGL_debug_renderer_info",
        "WEBGL_debug_shaders",
        "WEBGL_lose_context",
        "WEBGL_multi_draw",
        "WEBGL_provoking_vertex",
    };
  }
  return {
      "ANGLE_instanced_arrays",
      "EXT_blend_minmax",
      "EXT_clip_control",
      "EXT_color_buffer_half_float",
      "EXT_disjoint_timer_query",
      "EXT_float_blend",
      "EXT_frag_depth",
      "EXT_shader_texture_lod",
      "EXT_texture_compression_bptc",
      "EXT_texture_compression_rgtc",
      "EXT_texture_filter_anisotropic",
      "EXT_sRGB",
      "KHR_parallel_shader_compile",
      "OES_element_index_uint",
      "OES_fbo_render_mipmap",
      "OES_standard_derivatives",
      "OES_texture_float",
      "OES_texture_float_linear",
      "OES_texture_half_float",
      "OES_texture_half_float_linear",
      "OES_vertex_array_object",
      "WEBGL_color_buffer_float",
      "WEBGL_compressed_texture_s3tc",
      "WEBGL_compressed_texture_s3tc_srgb",
      "WEBGL_debug_renderer_info",
      "WEBGL_debug_shaders",
      "WEBGL_depth_texture",
      "WEBGL_draw_buffers",
      "WEBGL_lose_context",
      "WEBGL_multi_draw",
  };
}

}  // namespace kuromium
