import type { Parsed, QuestionKey } from "./types";

/** Keypad mapping, mirrors worker/heartline_worker/keypad.py. */
export const DIGIT_MAP: Record<string, Parsed> = { "1": "yes", "2": "no", "3": "unsure" };

export function parseDigit(digit: string | null | undefined): Parsed | null {
  if (!digit) return null;
  const d = digit.trim().slice(0, 1);
  return DIGIT_MAP[d] ?? null;
}

export const QUESTIONS: { key: QuestionKey; prompt: string; short: string }[] = [
  {
    key: "q1_breath",
    prompt: "Compared to yesterday, are you more short of breath?",
    short: "More short of breath",
  },
  {
    key: "q2_swelling",
    prompt: "Are your ankles or legs more swollen today?",
    short: "More ankle/leg swelling",
  },
  {
    key: "q3_pillows",
    prompt: "Did you need extra pillows to sleep last night?",
    short: "Extra pillows to sleep",
  },
];

export const READING_SENTENCE = "Today is a good day to take a walk outside with my family.";
