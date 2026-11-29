// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/noise.h"

#include <algorithm>
#include <cstring>

namespace kuromium {

uint64_t Mix64(uint64_t z) {
  z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
  z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
  return z ^ (z >> 31);
}

uint64_t HashOrigin(std::string_view origin) {
  // FNV-1a 64-bit followed by SplitMix64 avalanche.
  uint64_t h = 14695981039346656037ULL;
  for (unsigned char c : origin) {
    h ^= static_cast<uint64_t>(c);
    h *= 1099511628211ULL;
  }
  return Mix64(h);
}

uint64_t DeriveOriginSeed(uint64_t domain_seed, std::string_view origin) {
  return Mix64(domain_seed ^ (HashOrigin(origin) + 0x9e3779b97f4a7c15ULL));
}

int8_t PixelDelta(uint64_t origin_seed,
                  uint32_t x,
                  uint32_t y,
                  uint32_t channel) {
  uint64_t key = origin_seed ^ (static_cast<uint64_t>(x) << 32) ^
                 (static_cast<uint64_t>(y) << 8) ^
                 static_cast<uint64_t>(channel);
  uint64_t h = Mix64(key);
  // Sparse perturbation: touch ~1 in 16 pixels by +/-1 to stay invisible
  // while producing a distinct, stable per-origin hash.
  if ((h & 0x0fULL) != 0) {
    return 0;
  }
  return ((h >> 4) & 1ULL) ? 1 : -1;
}

double SubpixelDelta(uint64_t origin_seed, uint64_t index, double amplitude) {
  uint64_t h = Mix64(origin_seed ^ (index * 0x9e3779b97f4a7c15ULL));
  // Map 53 bits to [-1.0, +1.0].
  double unit = (static_cast<double>(h >> 11) * (1.0 / 9007199254740992.0)) *
                    2.0 -
                1.0;
  return unit * amplitude;
}

void ApplyCanvasNoiseRGBA(uint8_t* pixels,
                          int width,
                          int height,
                          size_t row_bytes,
                          int offset_x,
                          int offset_y,
                          uint64_t canvas_seed,
                          std::string_view origin) {
  if (!pixels || width <= 0 || height <= 0 || canvas_seed == 0) {
    return;
  }
  if (row_bytes < static_cast<size_t>(width) * 4U) {
    return;
  }

  // Canary & flat-region protection: require a realistic fingerprinting canvas
  // (>= 64x16 and >= 16 distinct upper-7-bit pixel colors) so 1-color / 2-color
  // tampering probes remain 100% bit-exact, AND classification is invariant to
  // bit-0 LSB perturbation (guaranteeing idempotence: f(f(x)) == f(x)).
  if (width < 64 || height < 16) {
    return;
  }
  constexpr uint32_t kUpperMask = 0xFEFEFEFFu;
  uint32_t distinct[16] = {};
  int distinct_count = 0;
  const int step_y = std::max(1, height / 48);
  const int step_x = std::max(1, width / 48);
  for (int y = 0; y < height && distinct_count < 16; y += step_y) {
    const uint8_t* row = pixels + static_cast<size_t>(y) * row_bytes;
    for (int x = 0; x < width && distinct_count < 16; x += step_x) {
      uint32_t px = 0;
      std::memcpy(&px, row + static_cast<size_t>(x) * 4U, sizeof(px));
      px &= kUpperMask;
      bool seen = false;
      for (int i = 0; i < distinct_count; ++i) {
        if (distinct[i] == px) {
          seen = true;
          break;
        }
      }
      if (!seen) {
        distinct[distinct_count++] = px;
      }
    }
  }
  if (distinct_count < 16) {
    return;
  }

  // Idempotent edge-only anti-aliasing perturbation:
  // Only pin bit 0 (LSB) of opaque (alpha == 255) gradient/text edge pixels
  // whose upper-7-bit RGB differs from both horizontal and vertical neighbors.
  // Because upper-7-bit values never change, re-applying noise after a
  // getImageData() -> putImageData() -> toDataURL() roundtrip yields the exact
  // same bytes (f(f(x)) == f(x)), while flat fills stay 100% untouched.
  const uint64_t origin_seed = DeriveOriginSeed(canvas_seed, origin);
  auto read_px_masked = [&](int x, int y) -> uint32_t {
    uint32_t v = 0;
    std::memcpy(&v,
                pixels + static_cast<size_t>(y) * row_bytes +
                    static_cast<size_t>(x) * 4U,
                sizeof(v));
    return v & kUpperMask;
  };
  for (int y = 1; y + 1 < height; ++y) {
    uint8_t* row = pixels + static_cast<size_t>(y) * row_bytes;
    const uint32_t abs_y = static_cast<uint32_t>(y + offset_y);
    for (int x = 1; x + 1 < width; ++x) {
      uint8_t* p = row + static_cast<size_t>(x) * 4U;
      if (p[3] != 255) continue;
      const uint32_t cur = read_px_masked(x, y);
      const bool h_edge = (cur != read_px_masked(x - 1, y)) &&
                          (cur != read_px_masked(x + 1, y));
      const bool v_edge = (cur != read_px_masked(x, y - 1)) &&
                          (cur != read_px_masked(x, y + 1));
      if (!h_edge || !v_edge) continue;
      const uint32_t abs_x = static_cast<uint32_t>(x + offset_x);
      for (uint32_t ch = 0; ch < 3; ++ch) {
        const uint64_t h = Mix64(origin_seed ^
                                 (static_cast<uint64_t>(abs_x) << 32) ^
                                 (static_cast<uint64_t>(abs_y) << 8) ^ ch);
        if ((h & 0x0fULL) != 0) continue;
        const uint8_t target_lsb = static_cast<uint8_t>((h >> 4) & 1ULL);
        p[ch] = static_cast<uint8_t>((p[ch] & 0xFEu) | target_lsb);
      }
    }
  }
}

void ApplyAudioNoiseFloat(float* samples,
                          size_t count,
                          uint32_t channel,
                          uint64_t audio_seed,
                          std::string_view origin) {
  if (!samples || count == 0 || audio_seed == 0) {
    return;
  }
  const uint64_t oseed = DeriveOriginSeed(audio_seed, origin);
  // Touch every 8th sample by +/- 1e-6f (inaudible, stable per origin).
  for (size_t i = 0; i < count; i += 8) {
    if (samples[i] == 0.0f) continue;
    const double delta =
        SubpixelDelta(oseed, (static_cast<uint64_t>(channel) << 40) ^ i, 1e-6);
    samples[i] = static_cast<float>(static_cast<double>(samples[i]) + delta);
  }
}

}  // namespace kuromium
