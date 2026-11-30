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

// Pixels per notch of a standard Windows mouse wheel at the OS defaults:
// WHEEL_DELTA (120) units per notch, SPI_GETWHEELSCROLLLINES/CHARS = 3, and
// Chromium's 100/3 px per line (ui/events/blink/web_input_event_builders_win.cc).
inline constexpr double kWindowsWheelPixelsPerNotch = 100.0;

// One axis of a WebMouseWheelEvent, WebKit sign convention (positive = up/left).
struct KUROMIUM_EXPORT WheelAxis {
  float delta = 0.0f;  // pixels (delta_x / delta_y)
  float ticks = 0.0f;  // notches (wheel_ticks_x / wheel_ticks_y)
};

// Maps a requested pixel delta to the axis a real Windows mouse wheel produces:
// rounded to whole WHEEL_DELTA units (at least one when nonzero) and computed
// with the native builder's float arithmetic, so wheelDelta == 1.2 * -delta.
// Zero (and -0) map to +0, as on a native single-axis wheel message.
KUROMIUM_EXPORT WheelAxis WindowsMouseWheelAxis(double delta_px);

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

// Generates one-notch wheel steps (kWindowsWheelPixelsPerNotch each) covering
// |total_delta_y| rounded to whole notches (at least one).
KUROMIUM_EXPORT std::vector<ScrollStep> GenerateScrollPlan(double total_delta_y,
                                                          uint64_t seed);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_HUMANIZE_H_
