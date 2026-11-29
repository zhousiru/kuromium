// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_NOISE_H_
#define COMPONENTS_KUROMIUM_NOISE_H_

#include <cstddef>
#include <cstdint>
#include <string_view>

#include "components/kuromium/kuromium_export.h"

namespace kuromium {

// Deterministic SplitMix64 hash/PRNG for per-origin + per-session noise.
KUROMIUM_EXPORT uint64_t Mix64(uint64_t z);
KUROMIUM_EXPORT uint64_t HashOrigin(std::string_view origin);
KUROMIUM_EXPORT uint64_t DeriveOriginSeed(uint64_t domain_seed,
                                         std::string_view origin);

// Returns deterministic integer delta in [-1, 1] for canvas/WebGL pixels.
KUROMIUM_EXPORT int8_t PixelDelta(uint64_t origin_seed,
                                 uint32_t x,
                                 uint32_t y,
                                 uint32_t channel);

// Returns deterministic float delta in [-amplitude, +amplitude] for audio/rects.
KUROMIUM_EXPORT double SubpixelDelta(uint64_t origin_seed,
                                    uint64_t index,
                                    double amplitude);

// Applies sparse deterministic RGBA (+/-1) noise in-place using absolute canvas
// coordinates so getImageData(), toDataURL(), and toBlob() remain pixel-identical.
// Skips uniform/solid-fill regions to defeat anti-bot solid-color canary checks.
KUROMIUM_EXPORT void ApplyCanvasNoiseRGBA(uint8_t* pixels,
                                         int width,
                                         int height,
                                         size_t row_bytes,
                                         int offset_x,
                                         int offset_y,
                                         uint64_t canvas_seed,
                                         std::string_view origin);

// Applies deterministic subtle floating-point perturbation (+/- 1e-6) to audio
// samples (WebAudio OfflineAudioContext / AudioBuffer / AnalyserNode).
KUROMIUM_EXPORT void ApplyAudioNoiseFloat(float* samples,
                                         size_t count,
                                         uint32_t channel,
                                         uint64_t audio_seed,
                                         std::string_view origin);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_NOISE_H_
