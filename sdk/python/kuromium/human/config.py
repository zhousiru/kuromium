"""Humanization configuration calibrated to real desktop human recordings (RFC-0001)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

HumanPreset = Literal["default", "careful", "fast"]


@dataclass(frozen=True)
class HumanConfig:
    # Mouse kinematics
    min_move_steps: int = 12
    max_move_steps: int = 34
    overshoot_chance: float = 0.22
    overshoot_px_min: float = 4.0
    overshoot_px_max: float = 14.0
    dwell_before_click_ms_min: float = 45.0
    dwell_before_click_ms_max: float = 75.0
    click_hold_ms_min: float = 78.0
    click_hold_ms_max: float = 125.0
    dblclick_gap_ms_min: float = 75.0
    dblclick_gap_ms_max: float = 135.0
    idle_drift_px: float = 2.5

    # Keyboard cadence (includes realistic rollover overlap)
    key_delay_ms_min: float = 65.0
    key_delay_ms_max: float = 175.0
    key_hold_ms_min: float = 55.0
    key_hold_ms_max: float = 115.0
    rollover_chance: float = 0.30
    typo_chance: float = 0.015
    typo_pause_ms_min: float = 90.0
    typo_pause_ms_max: float = 220.0

    # Wheel scrolling
    scroll_notch_px: float = 100.0
    scroll_step_ms_min: float = 18.0
    scroll_step_ms_max: float = 52.0
    scroll_burst_pause_ms_min: float = 70.0
    scroll_burst_pause_ms_max: float = 180.0
    scroll_overshoot_chance: float = 0.15


PRESETS: dict[str, HumanConfig] = {
    "default": HumanConfig(),
    "careful": HumanConfig(
        min_move_steps=18,
        max_move_steps=44,
        overshoot_chance=0.28,
        dwell_before_click_ms_min=65.0,
        dwell_before_click_ms_max=115.0,
        click_hold_ms_min=90.0,
        click_hold_ms_max=145.0,
        key_delay_ms_min=95.0,
        key_delay_ms_max=235.0,
        key_hold_ms_min=70.0,
        key_hold_ms_max=130.0,
        typo_chance=0.025,
    ),
    "fast": HumanConfig(
        min_move_steps=8,
        max_move_steps=18,
        overshoot_chance=0.10,
        dwell_before_click_ms_min=20.0,
        dwell_before_click_ms_max=40.0,
        click_hold_ms_min=45.0,
        click_hold_ms_max=75.0,
        key_delay_ms_min=35.0,
        key_delay_ms_max=85.0,
        key_hold_ms_min=30.0,
        key_hold_ms_max=60.0,
        typo_chance=0.0,
    ),
}


def resolve_config(
    preset: HumanPreset = "default",
    overrides: dict[str, Any] | None = None,
) -> HumanConfig:
    base = PRESETS.get(preset, PRESETS["default"])
    if not overrides:
        return base
    valid = {k: v for k, v in overrides.items() if hasattr(base, k)}
    return replace(base, **valid)
