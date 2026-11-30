/**
 * Humanization configuration calibrated to real desktop human recordings.
 */

export type HumanPreset = "default" | "careful" | "fast";

export interface HumanConfig {
  // Mouse kinematics
  minMoveSteps: number;
  maxMoveSteps: number;
  overshootChance: number;
  overshootPxMin: number;
  overshootPxMax: number;
  dwellBeforeClickMsMin: number;
  dwellBeforeClickMsMax: number;
  clickHoldMsMin: number;
  clickHoldMsMax: number;
  dblclickGapMsMin: number;
  dblclickGapMsMax: number;

  // Keyboard cadence (includes realistic rollover overlap)
  keyDelayMsMin: number;
  keyDelayMsMax: number;
  keyHoldMsMin: number;
  keyHoldMsMax: number;
  rolloverChance: number;
  typoChance: number;
  typoPauseMsMin: number;
  typoPauseMsMax: number;

  // Wheel scrolling
  scrollNotchPx: number;
  scrollStepMsMin: number;
  scrollStepMsMax: number;
}

const DEFAULT_CONFIG: HumanConfig = {
  minMoveSteps: 12,
  maxMoveSteps: 34,
  overshootChance: 0.22,
  overshootPxMin: 4.0,
  overshootPxMax: 14.0,
  dwellBeforeClickMsMin: 45.0,
  dwellBeforeClickMsMax: 75.0,
  clickHoldMsMin: 78.0,
  clickHoldMsMax: 125.0,
  dblclickGapMsMin: 75.0,
  dblclickGapMsMax: 135.0,
  keyDelayMsMin: 65.0,
  keyDelayMsMax: 175.0,
  keyHoldMsMin: 55.0,
  keyHoldMsMax: 115.0,
  rolloverChance: 0.3,
  typoChance: 0.015,
  typoPauseMsMin: 90.0,
  typoPauseMsMax: 220.0,
  scrollNotchPx: 100.0, // one Windows wheel notch (3 lines x 100/3 px)
  scrollStepMsMin: 18.0,
  scrollStepMsMax: 52.0,
};

export const HUMAN_PRESETS: Record<HumanPreset, HumanConfig> = {
  default: DEFAULT_CONFIG,
  careful: {
    ...DEFAULT_CONFIG,
    minMoveSteps: 18,
    maxMoveSteps: 44,
    overshootChance: 0.28,
    dwellBeforeClickMsMin: 65.0,
    dwellBeforeClickMsMax: 115.0,
    clickHoldMsMin: 90.0,
    clickHoldMsMax: 145.0,
    keyDelayMsMin: 95.0,
    keyDelayMsMax: 235.0,
    keyHoldMsMin: 70.0,
    keyHoldMsMax: 130.0,
    typoChance: 0.025,
  },
  fast: {
    ...DEFAULT_CONFIG,
    minMoveSteps: 8,
    maxMoveSteps: 18,
    overshootChance: 0.1,
    dwellBeforeClickMsMin: 20.0,
    dwellBeforeClickMsMax: 40.0,
    clickHoldMsMin: 45.0,
    clickHoldMsMax: 75.0,
    keyDelayMsMin: 35.0,
    keyDelayMsMax: 85.0,
    keyHoldMsMin: 30.0,
    keyHoldMsMax: 60.0,
    typoChance: 0.0,
  },
};

export function resolveHumanConfig(
  preset: HumanPreset = "default",
  overrides?: Partial<HumanConfig>,
): HumanConfig {
  const base = HUMAN_PRESETS[preset] ?? HUMAN_PRESETS.default;
  if (!overrides) return { ...base };
  const merged: HumanConfig = { ...base };
  for (const key of Object.keys(base) as Array<keyof HumanConfig>) {
    const val = overrides[key];
    if (typeof val === "number") {
      merged[key] = val;
    }
  }
  return merged;
}
