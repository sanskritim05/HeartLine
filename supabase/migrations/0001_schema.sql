-- HeartLine schema
-- Research prototype. Not a medical device. Not clinically validated. No real patient data.

-- gen_random_uuid() is built into Postgres 13+ (Supabase runs 15+); no extension needed.

-- ---------------------------------------------------------------------------
-- Nurses: which authenticated users may use the dashboard.
-- ---------------------------------------------------------------------------
create table if not exists public.nurses (
  user_id     uuid primary key references auth.users (id) on delete cascade,
  display_name text,
  created_at  timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- Patients (fake demo patients and consenting adult volunteers only)
-- ---------------------------------------------------------------------------
create table if not exists public.patients (
  id                uuid primary key default gen_random_uuid(),
  name              text not null,
  phone_number      text not null unique,          -- E.164, e.g. +14105551234
  alt_phone_numbers text[] not null default '{}',  -- other lines the patient may call from
  nurse_phone       text not null,                 -- E.164; receives SMS alerts
  discharge_date    date,
  enrolled_at       timestamptz not null default now(),
  active            boolean not null default true,
  is_demo           boolean not null default false,
  is_study          boolean not null default false -- volunteer study participant: never alerts
);

create index if not exists patients_alt_phones_idx on public.patients using gin (alt_phone_numbers);

-- ---------------------------------------------------------------------------
-- Calls (phone calls and demo/study WAV uploads)
-- ---------------------------------------------------------------------------
create table if not exists public.calls (
  id                uuid primary key default gen_random_uuid(),
  patient_id        uuid not null references public.patients (id) on delete cascade,
  direction         text not null check (direction in ('outbound', 'inbound', 'upload')),
  started_at        timestamptz not null default now(),
  ended_at          timestamptz,
  caller_number     text,
  line_key          text not null,                 -- normalized number (or upload:<label>)
  twilio_call_sid   text unique,
  status            text not null default 'initiated', -- Twilio call status
  processing_status text not null default 'none'
    check (processing_status in ('none', 'pending', 'processing', 'processed', 'unusable', 'error')),
  processing_error  text
);

create index if not exists calls_patient_started_idx on public.calls (patient_id, started_at desc);
create index if not exists calls_pending_idx on public.calls (processing_status) where processing_status = 'pending';

-- ---------------------------------------------------------------------------
-- Keypad responses
-- ---------------------------------------------------------------------------
create table if not exists public.responses (
  id           uuid primary key default gen_random_uuid(),
  call_id      uuid not null references public.calls (id) on delete cascade,
  question_key text not null check (question_key in ('q1_breath', 'q2_swelling', 'q3_pillows')),
  digit        text,
  parsed_value text check (parsed_value in ('yes', 'no', 'unsure')),
  created_at   timestamptz not null default now(),
  unique (call_id, question_key)
);

-- ---------------------------------------------------------------------------
-- Recordings
-- ---------------------------------------------------------------------------
create table if not exists public.recordings (
  id                   uuid primary key default gen_random_uuid(),
  call_id              uuid not null references public.calls (id) on delete cascade,
  task                 text not null default 'reading' check (task in ('reading')),
  twilio_recording_sid text,
  twilio_recording_url text,
  storage_path         text,                     -- path inside the 'recordings' bucket
  duration_s           double precision,
  created_at           timestamptz not null default now(),
  unique (call_id, task)
);

-- ---------------------------------------------------------------------------
-- Speech timing features (no jitter/shimmer by design)
-- ---------------------------------------------------------------------------
create table if not exists public.speech_features (
  call_id            uuid primary key references public.calls (id) on delete cascade,
  speech_rate_wps    double precision,  -- words / speaking duration
  articulation_rate  double precision,  -- syllables / voiced time (pauses excluded)
  mean_pause_s       double precision,
  pause_count        integer,
  pause_ratio        double precision,  -- total pause / speaking duration
  longest_pause_s    double precision,
  mean_phrase_len_s  double precision,  -- mean voiced run between pauses (~ words per breath)
  voiced_ratio       double precision,  -- voiced time / total file duration
  total_duration_s   double precision,
  snr_estimate       double precision,  -- dB
  vad_method         text,
  quality_ok         boolean not null default true,
  quality_reason     text,
  created_at         timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- Baselines: per patient AND per phone line
-- ---------------------------------------------------------------------------
create table if not exists public.baselines (
  patient_id   uuid not null references public.patients (id) on delete cascade,
  line_key     text not null,
  feature_name text not null,
  mean         double precision not null,
  std          double precision not null,
  n_samples    integer not null,
  updated_at   timestamptz not null default now(),
  primary key (patient_id, line_key, feature_name)
);

-- ---------------------------------------------------------------------------
-- Risk assessments
-- ---------------------------------------------------------------------------
create table if not exists public.risk_assessments (
  id              uuid primary key default gen_random_uuid(),
  call_id         uuid not null unique references public.calls (id) on delete cascade,
  patient_id      uuid not null references public.patients (id) on delete cascade,
  line_key        text not null,
  level           text not null check (level in ('calibrating', 'green', 'yellow', 'red', 'unusable')),
  score           double precision,
  keypad_score    double precision,
  voice_score     double precision,
  reasons         jsonb not null default '[]'::jsonb,  -- [{text, points}] plain English
  feature_details jsonb not null default '{}'::jsonb,  -- {feature: {value, mean, std, z, deviated}}
  voice_flags     text[] not null default '{}',        -- features deviating in the bad direction
  audio_usable    boolean not null default false,      -- passed the quality gate
  alert_sent      boolean not null default false,
  assessed_at     timestamptz not null,                -- = call started_at (for history ordering)
  created_at      timestamptz not null default now()
);

create index if not exists risk_patient_time_idx on public.risk_assessments (patient_id, assessed_at desc);

-- ---------------------------------------------------------------------------
-- Alerts (nurse SMS)
-- ---------------------------------------------------------------------------
create table if not exists public.alerts (
  id                 uuid primary key default gen_random_uuid(),
  patient_id         uuid not null references public.patients (id) on delete cascade,
  call_id            uuid references public.calls (id) on delete set null,
  sent_at            timestamptz not null default now(),
  alert_day          date not null,                   -- local calendar day of the call
  message            text not null,
  delivery           text not null default 'sent' check (delivery in ('sent', 'simulated', 'failed')),
  twilio_message_sid text,
  error              text,
  acknowledged_at    timestamptz,
  acknowledged_by    uuid references auth.users (id),
  unique (patient_id, alert_day)                      -- max one alert per patient per day
);

-- ---------------------------------------------------------------------------
-- Volunteer validation study sessions
-- ---------------------------------------------------------------------------
create table if not exists public.study_sessions (
  id               uuid primary key default gen_random_uuid(),
  participant_code text not null,                    -- e.g. P01; never a real name
  session_day      integer not null check (session_day >= 1),
  channel          text not null check (channel in ('landline', 'cell', 'smartphone_local')),
  state            text not null check (state in ('rest', 'exertion')),
  call_id          uuid references public.calls (id) on delete set null,
  upload_path      text,
  device           text,                             -- e.g. "cordless landline" (no serial numbers)
  secs_after_exertion integer,                       -- end of stair climbing -> start of reading
  borg_breathlessness integer check (borg_breathlessness between 0 and 10),
  notes            text,
  created_at       timestamptz not null default now(),
  unique (participant_code, session_day, channel, state)
);

-- ---------------------------------------------------------------------------
-- Dashboard overview: one row per patient with latest status.
-- security_invoker makes the view respect the caller's RLS.
-- ---------------------------------------------------------------------------
create or replace view public.patient_overview
with (security_invoker = true) as
select
  p.*,
  lc.started_at  as last_call_at,
  lc.processing_status as last_processing_status,
  lr.level       as latest_level,
  lr.score       as latest_score,
  lr.reasons     as latest_reasons,
  lr.assessed_at as latest_assessed_at,
  (select count(*) from public.alerts a
     where a.patient_id = p.id and a.acknowledged_at is null) as open_alerts
from public.patients p
left join lateral (
  select c.started_at, c.processing_status from public.calls c
  where c.patient_id = p.id order by c.started_at desc limit 1
) lc on true
left join lateral (
  select r.level, r.score, r.reasons, r.assessed_at from public.risk_assessments r
  where r.patient_id = p.id order by r.assessed_at desc limit 1
) lr on true;
