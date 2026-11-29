// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_HUMANIZE_H_
#define COMPONENTS_KUROMIUM_HUMANIZE_H_

#include <cstdint>
#include <string_view>
#include <vector>

#include "components/kuromium/kuromium_export.h"

namespace kuromium {

struct KUROMIUM_EXPORT MousePoint {
  double x = 0.0;
  double y = 0.0;
  int32_t dt_ms = 0;
};

struct KUROMIUM_EXPORT KeyTiming {
  int32_t delay_ms = 0;
  int32_t hold_ms = 0;
};

struct KUROMIUM_EXPORT ScrollStep {
  double delta_y = 0.0;
  int32_t dt_ms = 0;
};

// Generates a Fitts's-law cubic Bezier mouse path with natural arc, ease-in/out
// velocity curve, slight overshoot on longer moves, and subtle hand micro-jitter.
KUROMIUM_EXPORT std::vector<MousePoint> GenerateMouseTrajectory(
    double from_x,
    double from_y,
    double to_x,
    double to_y,
    uint64_t seed);

// Generates human-like inter-key and key-hold timings for typing |text|.
KUROMIUM_EXPORT std::vector<KeyTiming> GenerateTypingPlan(std::string_view text,
                                                         uint64_t seed);

// Generates inertial wheel scroll steps summing to |total_delta_y|.
KUROMIUM_EXPORT std::vector<ScrollStep> GenerateScrollPlan(double total_delta_y,
                                                          uint64_t seed);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_HUMANIZE_H_
