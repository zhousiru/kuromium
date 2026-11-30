// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/humanize.h"

#include <algorithm>
#include <cmath>

#include "components/kuromium/noise.h"

namespace kuromium {

namespace {

double RandUnit(uint64_t* state) {
  *state = Mix64(*state + 0x9e3779b97f4a7c15ULL);
  return static_cast<double>(*state >> 11) * (1.0 / 9007199254740992.0);
}

double RandRange(uint64_t* state, double lo, double hi) {
  return lo + RandUnit(state) * (hi - lo);
}

// Minimum-jerk easing: 10t^3 - 15t^4 + 6t^5 (matches human arm kinematics).
double MinimumJerk(double t) {
  double t2 = t * t;
  double t3 = t2 * t;
  return t3 * (10.0 + t * (-15.0 + 6.0 * t));
}

}  // namespace

std::vector<MousePoint> GenerateMouseTrajectory(double from_x,
                                                double from_y,
                                                double to_x,
                                                double to_y,
                                                uint64_t seed) {
  uint64_t rng = seed != 0 ? seed : 0x51A7C0DEULL;
  const double dx = to_x - from_x;
  const double dy = to_y - from_y;
  const double dist = std::hypot(dx, dy);

  if (dist < 1.5) {
    return {{to_x, to_y, 12}};
  }

  // Fitts's law duration estimate (ms): 120 + 95 * log2(dist / 8 + 1).
  const double total_ms =
      std::clamp(110.0 + 85.0 * std::log2(dist / 8.0 + 1.0) *
                             RandRange(&rng, 0.85, 1.2),
                 90.0, 950.0);
  const int steps = std::clamp(static_cast<int>(total_ms / 11.0), 10, 65);

  // Perpendicular unit vector for natural arc curvature.
  const double nx = -dy / dist;
  const double ny = dx / dist;
  const double arc_sign = (RandUnit(&rng) < 0.5) ? -1.0 : 1.0;
  const double arc1 = arc_sign * dist * RandRange(&rng, 0.04, 0.16);
  const double arc2 = arc_sign * dist * RandRange(&rng, 0.02, 0.10);

  // Slight overshoot on medium/long moves, then settle back to target.
  double end_x = to_x;
  double end_y = to_y;
  bool do_overshoot = dist > 140.0 && RandUnit(&rng) < 0.45;
  if (do_overshoot) {
    const double over = RandRange(&rng, 3.0, 9.0);
    end_x = to_x + (dx / dist) * over;
    end_y = to_y + (dy / dist) * over;
  }

  const double c1x = from_x + dx * RandRange(&rng, 0.22, 0.36) + nx * arc1;
  const double c1y = from_y + dy * RandRange(&rng, 0.22, 0.36) + ny * arc1;
  const double c2x = from_x + dx * RandRange(&rng, 0.64, 0.82) + nx * arc2;
  const double c2y = from_y + dy * RandRange(&rng, 0.64, 0.82) + ny * arc2;

  std::vector<MousePoint> pts;
  pts.reserve(static_cast<size_t>(steps + 4));

  for (int i = 1; i <= steps; ++i) {
    const double raw_t = static_cast<double>(i) / static_cast<double>(steps);
    const double t = MinimumJerk(raw_t);
    const double u = 1.0 - t;
    const double u2 = u * u;
    const double t2 = t * t;

    double px = u2 * u * from_x + 3.0 * u2 * t * c1x + 3.0 * u * t2 * c2x +
                t2 * t * end_x;
    double py = u2 * u * from_y + 3.0 * u2 * t * c1y + 3.0 * u * t2 * c2y +
                t2 * t * end_y;

    // Subtle physiological hand tremor in the middle of the path.
    if (i < steps) {
      const double envelope = std::sin(raw_t * 3.14159265);
      px += RandRange(&rng, -0.7, 0.7) * envelope;
      py += RandRange(&rng, -0.7, 0.7) * envelope;
    }

    const int32_t dt = std::max(
        5, static_cast<int32_t>(std::lround((total_ms / steps) *
                                            RandRange(&rng, 0.75, 1.30))));
    pts.push_back({px, py, dt});
  }

  if (do_overshoot) {
    // Micro-correction back onto exact target.
    const double mid_x = (end_x + to_x) * 0.5;
    const double mid_y = (end_y + to_y) * 0.5;
    pts.push_back({mid_x, mid_y, static_cast<int32_t>(RandRange(&rng, 18, 34))});
    pts.push_back({to_x, to_y, static_cast<int32_t>(RandRange(&rng, 16, 30))});
  } else if (!pts.empty()) {
    pts.back().x = to_x;
    pts.back().y = to_y;
  }

  return pts;
}

std::vector<KeyTiming> GenerateTypingPlan(std::string_view text,
                                          uint64_t seed) {
  uint64_t rng = seed != 0 ? seed : 0x7799B3D5ULL;
  std::vector<KeyTiming> plan;
  plan.reserve(text.size());

  for (size_t i = 0; i < text.size(); ++i) {
    const char c = text[i];
    double base_delay = RandRange(&rng, 52.0, 128.0);
    if (c == ' ' || c == '.' || c == ',' || c == '@' || c == '\n') {
      base_delay += RandRange(&rng, 35.0, 110.0);
    } else if (i > 0 && text[i - 1] == c) {
      // Repeated character is slightly faster.
      base_delay *= 0.75;
    }
    const int32_t delay_ms = static_cast<int32_t>(std::lround(base_delay));
    const int32_t hold_ms =
        static_cast<int32_t>(std::lround(RandRange(&rng, 28.0, 74.0)));
    plan.push_back({delay_ms, hold_ms});
  }
  return plan;
}

WheelAxis WindowsMouseWheelAxis(double delta_px) {
  constexpr int kWheelDelta = 120;  // WHEEL_DELTA
  if (!std::isfinite(delta_px) || delta_px == 0.0) {
    return {};
  }
  double units =
      std::round(delta_px * kWheelDelta / kWindowsWheelPixelsPerNotch);
  if (units == 0.0) {
    units = std::copysign(1.0, delta_px);
  }
  // Same operations and types as WebMouseWheelEventBuilder::Build().
  const float wheel_delta = static_cast<float>(units);
  const float num_ticks = wheel_delta / kWheelDelta;
  float scroll_delta = num_ticks;
  scroll_delta *= 3.0f;  // default scroll lines / chars per notch
  static constexpr float kScrollbarPixelsPerLine = 100.0f / 3.0f;
  scroll_delta *= kScrollbarPixelsPerLine;
  return {scroll_delta, num_ticks};
}

std::vector<ScrollStep> GenerateScrollPlan(double total_delta_y,
                                           uint64_t seed) {
  uint64_t rng = seed != 0 ? seed : 0x5C8011ULL;
  if (!(std::abs(total_delta_y) >= 1.0)) {
    return {};
  }
  const int notches = static_cast<int>(std::clamp(
      std::round(std::abs(total_delta_y) / kWindowsWheelPixelsPerNotch), 1.0,
      4096.0));
  const double step = std::copysign(kWindowsWheelPixelsPerNotch, total_delta_y);
  std::vector<ScrollStep> plan;
  plan.reserve(static_cast<size_t>(notches));
  for (int i = 0; i < notches; ++i) {
    const int32_t dt =
        static_cast<int32_t>(std::lround(RandRange(&rng, 18.0, 52.0)));
    plan.push_back({step, dt});
  }
  return plan;
}

}  // namespace kuromium
