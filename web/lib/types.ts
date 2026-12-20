export type Level = "calibrating" | "green" | "yellow" | "red" | "unusable";
export type Parsed = "yes" | "no" | "unsure";
export type QuestionKey = "q1_breath" | "q2_swelling" | "q3_pillows";

export interface Patient {
  id: string;
  name: string;
  phone_number: string | null; // null only for study volunteers (never called)
  alt_phone_numbers: string[];
  nurse_phone: string | null;
  discharge_date: string | null;
  enrolled_at: string;
  active: boolean;
  is_demo: boolean;
  is_study: boolean;
}

export interface PatientOverview extends Patient {
  last_call_at: string | null;
  last_processing_status: string | null;
  latest_level: Level | null;
  latest_score: number | null;
  latest_reasons: Reason[] | null;
  latest_assessed_at: string | null;
  open_alerts: number;
}

export interface Reason {
  text: string;
  points: number;
}

export interface FeatureDetail {
  value: number;
  mean: number;
  std: number;
  std_eff: number;
  z: number;
  deviated: boolean;
}

export interface RiskAssessment {
  id: string;
  call_id: string;
  level: Level;
  score: number | null;
  keypad_score: number | null;
  voice_score: number | null;
  reasons: Reason[];
  feature_details: Record<string, FeatureDetail>;
  voice_flags: string[];
  audio_usable: boolean;
  alert_sent: boolean;
  assessed_at: string;
  line_key: string;
}

export interface SpeechFeatures {
  call_id: string;
  speech_rate_wps: number;
  articulation_rate: number;
  mean_pause_s: number;
  pause_count: number;
  pause_ratio: number;
  longest_pause_s: number;
  mean_phrase_len_s: number;
  voiced_ratio: number;
  total_duration_s: number;
  snr_estimate: number;
  quality_ok: boolean;
  quality_reason: string | null;
}

export interface Recording {
  id: string;
  call_id: string;
  storage_path: string | null;
  duration_s: number | null;
}

export interface ResponseRow {
  question_key: QuestionKey;
  digit: string | null;
  parsed_value: Parsed | null;
}

export interface Call {
  id: string;
  patient_id: string;
  direction: "outbound" | "inbound" | "upload";
  started_at: string;
  line_key: string;
  status: string;
  processing_status: string;
  processing_error: string | null;
}

export interface CallWithDetails extends Call {
  responses: ResponseRow[];
  recordings: Recording[];
  risk_assessments: RiskAssessment | RiskAssessment[] | null;
  speech_features: SpeechFeatures | SpeechFeatures[] | null;
}

export interface Alert {
  id: string;
  patient_id: string;
  call_id: string | null;
  sent_at: string;
  message: string;
  delivery: "sent" | "simulated" | "failed";
  acknowledged_at: string | null;
}

/** PostgREST embeds one-to-one relations as an object, others as arrays; normalize. */
export function one<T>(x: T | T[] | null | undefined): T | null {
  if (Array.isArray(x)) return x[0] ?? null;
  return x ?? null;
}
