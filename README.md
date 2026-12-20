# HeartLine: an any-phone daily check-in for heart failure patients

> **⚠ Research prototype. Not a medical device. Not clinically validated. No real patient data.**
> HeartLine is a nurse **triage** aid. It never outputs a diagnosis.

HeartLine calls a patient once a day after hospital discharge, on **any phone** (landline, flip phone or
smartphone) with no app. It asks three keypad questions and has the patient read one fixed sentence aloud.
It compares the answers and speech **timing** features with that patient's own baseline, kept **separately for
each phone line** they use. When something changes meaningfully, it texts a nurse: *"Call this patient today."*

Voice-based heart failure monitoring has been validated on smartphone apps (e.g. Cordio HearO). HeartLine
brings the idea to anyone with a phone number, especially low-income seniors without smartphones, by
working over ordinary phone calls.

Built for the Johns Hopkins Healthcare Design Competition (Digital Health track).

---

## Contents
1. [How it works](#how-it-works)
2. [Architecture](#architecture)
3. [Repository layout](#repository-layout)
4. [Quick start (offline, no accounts)](#quick-start-offline-no-accounts)
5. [Full setup](#full-setup) (Supabase, Twilio, local web + worker, Vercel)
6. [Demo script](#demo-script)
7. [Validation study](#validation-study)
8. [Results summary](#results-summary)
9. [Design decisions](#design-decisions)
10. [Limitations](#limitations) · [Next steps](#next-steps)

---

## How it works

**The call** (about 90 seconds, slow and clear speech):
1. "Hello Maria. This is HeartLine…" (mentions *"If this is an emergency, hang up and call 911"*)
2. Q1 *Compared to yesterday, are you more short of breath?* Press 1 yes / 2 no / 3 not sure
3. Q2 *Are your ankles or legs more swollen today?*
4. Q3 *Did you need extra pillows to sleep last night?* (each question is repeated once if there is no answer)
5. After a beep the patient reads: *"Today is a good day to take a walk outside with my family."* (up to 15 s)
6. Closing: a nurse may call if anything changed, plus the 911 reminder.

Patients can also **call in**: the caller is matched by phone number (primary or "other phones").

**Speech timing features** (no jitter or shimmer, because phone codecs distort them). The audio is converted to
mono, 8 kHz and 300–3400 Hz so that phone and wideband recordings are comparable. Voice activity detection uses
webrtcvad with an energy-based fallback, rejects breath noise with a periodicity check, and treats gaps over 150 ms as pauses. From that:

| feature | meaning | concerning if |
|---|---|---|
| speech_rate_wps | 13 words / speaking time | ↓ (scored) |
| mean_pause_s | mean pause length | ↑ (scored) |
| pause_ratio | pause time / speaking time | ↑ (scored) |
| mean_phrase_len_s | voiced run between pauses (≈ words per breath) | ↓ (scored) |
| articulation_rate, pause_count, longest_pause_s, voiced_ratio | shown on charts, not scored | |
| snr_estimate | recording quality | quality gate |

**Quality gate:** low SNR (< 10 dB), too short, no speech, or an implausible rate makes the call *unusable*.
Voice is not scored and there is no voice alert.

**Baselines (per patient AND per phone line):** the first 5 usable calls on a line are *calibrating* (no
voice-based alerts). After that, z-scores use a minimum-std floor, and the baseline is updated with an
exponentially weighted mean on **green days only**, so it never "learns" a deterioration.

**Risk rules** (transparent; every weight is in [`worker/heartline_worker/config.py`](worker/heartline_worker/config.py)):

| signal | points |
|---|---|
| Q1 breath YES / Q2 swelling YES / Q3 pillows YES | +2 / +1 / +1 |
| any "not sure" | +0.5 each |
| each scored voice feature with z ≥ 2 in the concerning direction | +1 if it also deviated on ≥ 2 of the last 3 usable calls, else +0.5; voice total capped at +3 |
| **level** | green < 2 ≤ **yellow** < 4 ≤ **red** |

Reasons are plain English, e.g. *"Pressed YES for more short of breath"*, *"Pauses 45% longer than this
patient's baseline on this phone"*. **Red** triggers an SMS to the nurse (yellow too if `ALERT_ON_YELLOW=true`),
at most once per patient per day:

> HeartLine: Call Maria (+14105550101) today. Reasons: Pressed YES for more short of breath; Pauses 105% longer than this patient's baseline on this phone (+3 more). Dashboard: https://…/patients/…

Safety choices: keypad answers are **always** scored, even while a line is calibrating or the recording is
unusable, so a YES to breathlessness is never dropped. Study volunteers never trigger SMS.

## Architecture

```mermaid
flowchart LR
  subgraph Phone["Any phone"]
    P["Patient<br/>landline / flip / smartphone"]
  end
  subgraph Twilio["Twilio (trial)"]
    TV["Voice: TwiML call flow<br/>DTMF + Record"]
    TS["SMS"]
  end
  subgraph Vercel["Vercel (free Hobby)"]
    CRON["Vercel Cron<br/>/api/cron/daily"]
    API["Route handlers<br/>/api/twilio/voice, /recording, /status<br/>/api/calls/start"]
    UI["Nurse dashboard<br/>Next.js + Supabase Auth"]
  end
  subgraph Supabase["Supabase (free)"]
    DB[("Postgres + RLS")]
    ST[("Storage: recordings")]
  end
  W["Python worker<br/>VAD, timing features,<br/>per-line baselines, risk, alerts"]
  N["Nurse phone"]

  CRON --> API -- "REST: place call" --> TV
  P <-- "call" --> TV
  TV -- "webhooks (signed)" --> API -- "calls, responses, recordings" --> DB
  W -- "poll pending calls" --> DB
  W -- "download recording" --> TV
  W -- "archive audio" --> ST
  W -- "features, baselines, risk" --> DB
  W -- "red alert" --> TS --> N
  UI -- "read (RLS: nurses)" --> DB
  UI -- "signed audio URLs, demo uploads" --> ST
```

- **Web** (`web/`): Next.js 16 App Router, TypeScript strict, Tailwind 4, Recharts. Nurse dashboard + Twilio webhook route handlers + cron.
- **Database** (`supabase/migrations/`): Postgres with Row Level Security. The dashboard runs as an authenticated user listed in `nurses`; the worker and webhooks use the service-role key (server-side only).
- **Worker** (`worker/`): Python. Polls for `processing_status = 'pending'` calls, downloads audio with Twilio credentials, archives it to Storage, computes features, updates baselines and risk, and sends SMS.

## Repository layout

```
heartline/
  web/                        Next.js app (deployed to Vercel; Vercel "Root Directory" = web)
    app/(dashboard)/          patient list, patient detail, add patient, demo upload, study tab
    app/api/twilio/voice/     TwiML entry (inbound + outbound) and [step] (ask/answer/reading/done)
    app/api/twilio/recording/ recording status callback -> queue for worker
    app/api/twilio/status/    call status callback -> keypad-only scoring if no recording
    app/api/calls/start/      POST /api/calls/start/{patientId} (Call now button + cron secret)
    app/api/cron/daily/       Vercel Cron entry point
    lib/                      supabase clients, twilio helpers + signature validation, TwiML builders
    proxy.ts                  session refresh + login redirect (Next 16 "proxy" = middleware)
    tests/                    vitest: TwiML flow, keypad parsing, phone normalization, sort order
  worker/
    heartline_worker/         config, audio_io, vad, audio_features, baseline, risk, keypad,
                              alerts, db, pipeline, main (loop), serve (loop + health port), synth, study_stats
    scripts/                  analyze_wav, make_demo_wavs, seed_demo, simulate_study_data,
                              study_analysis, make_figures
    tests/                    pytest (79 tests)
    Dockerfile                worker image for Hugging Face Spaces / Render
  supabase/migrations/        0001_schema.sql, 0002_rls.sql, 0003_storage.sql, 0004_study_volunteers.sql
  study/session_log_template.csv
  STUDY_PROTOCOL.md
  .github/workflows/          ci.yml (tests), worker.yml (free scheduled worker)
  .env.example
```

## Quick start (offline, no accounts)

Everything below runs locally with no Supabase or Twilio account.

```bash
cd worker
python3.12 -m venv .venv && source .venv/bin/activate      # Python 3.10–3.12 recommended
pip install -r requirements.txt
python -m pytest                                            # 79 tests
python scripts/make_demo_wavs.py                            # synthetic demo recordings -> demo_audio/
python scripts/analyze_wav.py demo_audio/normal_1.wav --plot demo_audio/normal_1.png
python scripts/analyze_wav.py demo_audio/breathless.wav --baseline 'demo_audio/normal_*.wav' --keypad 1,2,2
python scripts/analyze_wav.py demo_audio/low_snr.wav        # quality gate -> unusable
python scripts/seed_demo.py --dry-run                       # 6 fake patients x 14 days through the real pipeline
```

Analyze **your own voice**: record the sentence on any phone, save it as WAV or m4a (m4a needs `ffmpeg`), and run
`analyze_wav.py` on it. The `--baseline` option lets you compare a "breathless" recording with normal ones.

```bash
cd ../web && npm ci && npm test                             # 26 TypeScript tests
```

## Full setup

Every manual step is listed. Budget: $0 (Vercel Hobby, Supabase free, Twilio trial credit).

### 1. Supabase (database, auth, storage)
1. Create a free project at <https://supabase.com> and wait until it is ready.
2. **SQL Editor** → run the four files in `supabase/migrations/` **in order** (`0001_schema.sql`, `0002_rls.sql`, `0003_storage.sql`, `0004_study_volunteers.sql`).
   *(CLI alternative: `supabase init` (keep the existing migrations), `supabase link --project-ref <ref>`, `supabase db push`.)*
3. **Authentication → Sign In / Providers**: turn **off** "Allow new users to sign up" (nurses are added by hand).
4. **Authentication → Users → Add user**: create a nurse login (email + password, auto-confirm).
5. **SQL Editor**: give that user nurse access:
   ```sql
   insert into public.nurses (user_id, display_name)
   select id, 'Demo Nurse' from auth.users where email = 'nurse@example.com';
   ```
6. **Project Settings → API**: copy the Project URL, the `anon` key and the `service_role` key (the service-role key is secret).

### 2. Twilio (calls + SMS)

> **Twilio's free trial is not enough for the automated phone flow (checked December 2026).** Trial accounts get
> a *shared* Twilio number that you can't point at your own webhooks, `<Record>` is replaced by a "not available
> on trial accounts" message, outbound calls must use Twilio's template scripts, and SMS bodies must be Twilio
> templates. See <https://www.twilio.com/docs/usage/trials>. The automated call therefore needs an **upgraded
> (paid) account**: roughly $1/month for the number plus about 2¢ per one-minute check-in (check current prices).
> Texting from a US local number also needs A2P 10DLC registration; until then keep `SEND_SMS=false`, and alerts
> appear on the dashboard as *simulated*. **The volunteer study does not need Twilio at all** (see
> [Validation study](#validation-study)).

1. Sign up at <https://www.twilio.com/try-twilio>, **upgrade** the account, and buy a **phone number** with Voice (+ SMS).
2. **Verified Caller IDs** (Console → Phone Numbers → Manage → Verified Caller IDs): add every phone HeartLine
   will call or text, and every phone that will call in: your demo phone(s), the nurse phone, and volunteers' landlines and cells.
   Trial accounts can only reach verified numbers.
3. Copy the **Account SID** and **Auth Token** (Console → Account Info).
4. Configure your Twilio number (Phone Numbers → Active numbers → your number), once you have a public URL (step 4 or 5):
   - *A call comes in*: **Webhook**, `https://<APP_BASE_URL>/api/twilio/voice`, **HTTP POST**
   - *Call status changes*: `https://<APP_BASE_URL>/api/twilio/status`, **HTTP POST**
5. Trial behaviour to expect: calls start with a short Twilio trial announcement, and **outbound calls ask the
   callee to press a key** before HeartLine starts. SMS bodies start with "Sent from your Twilio trial account".

### 3. Environment variables
```bash
cp .env.example .env            # worker (repo root)
cp .env.example web/.env.local  # web
```
Fill in the Supabase and Twilio values, a random `CRON_SECRET` (`openssl rand -hex 32`), and `APP_BASE_URL`.
Keep `DEMO_MODE=false` anywhere Twilio can reach. It disables webhook signature checks.

### 4. Run locally
```bash
# terminal 1: worker
cd worker && source .venv/bin/activate
python scripts/seed_demo.py --reset          # 6 FAKE demo patients with 14 days of history
python -m heartline_worker.main              # leave running (Ctrl-C to stop)

# terminal 2: web
cd web && npm ci && npm run dev              # http://localhost:3000, sign in as the nurse

# terminal 3 (only for live Twilio calls to your laptop): public https tunnel
npx cloudflared tunnel --url http://localhost:3000     # or: ngrok http 3000
# set APP_BASE_URL to the https URL in BOTH .env files, restart web + worker,
# and point the Twilio number's webhooks at it (step 2.4)
```

### 5. Deploy
**Web on Vercel (free Hobby):**
1. Push this repo to GitHub (`git init && git add . && git commit -m "HeartLine" && git push`).
2. <https://vercel.com/new> → import the repo → set **Root Directory = `web`** (framework: Next.js).
3. Add the environment variables from `.env.example` (all except the worker-only ones). Set `APP_BASE_URL` to the Vercel URL, e.g. `https://heartline.vercel.app`.
4. Deploy, then point the Twilio number's webhooks (step 2.4) at the Vercel URL.
5. **Cron:** `web/vercel.json` schedules `/api/cron/daily` at 15:00 UTC (≈10 am US Eastern). Hobby crons run once a day and can fire any time within that hour. Vercel sends `Authorization: Bearer $CRON_SECRET` automatically when `CRON_SECRET` is set. The cron calls active patients who are not demo or study patients and haven't checked in today.

**Worker (free options):**
- **Local** during development and the study: `python -m heartline_worker.main`.
- **Hugging Face Spaces (Docker, free CPU):** create a Space with SDK = Docker, push the contents of `worker/` (it has a `Dockerfile`), and add the secrets `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `APP_BASE_URL`. It runs `heartline_worker.serve` (polling loop + health page on port 7860). Free Spaces sleep after a period without visitors, so open the Space page (or ping it) to wake it.
- **Render (free web service):** New → Web Service from the repo, Root Directory `worker`, Docker runtime, same env vars. Free services spin down when idle, so keep it awake with an uptime pinger. Render background workers are not free.
- **GitHub Actions (no server):** `.github/workflows/worker.yml` runs `--once` every ~5 minutes (GitHub may delay scheduled runs). Add the same values as repository secrets. Free minutes are generous for public repos and limited for private ones.

## Demo script

**Before:** worker running, dashboard open on the patient list, your phone verified in Twilio and enrolled via **Add patient** (with your verified number as the nurse phone so you receive the SMS).

1. **Dashboard tour:** the disclaimer banner, patients sorted red → yellow → calibrating → green. Open **Maria Lopez**
   (seeded): voice timing drifts from day 10, YES answers on days 12–14 → red, with plain-English reasons and charts
   showing points leaving the shaded per-phone baseline band.
2. Open **James Carter**: he switched to a cell phone on day 9. His new line *recalibrated* instead of alarming,
   because each phone has its own baseline.
3. **Dorothy Kim**: day 8 was a noisy line → *unusable*, so no false alarm.
4. **Live call from a basic phone:** click **Call now** on your own patient page (or dial the Twilio number from
   your flip phone or landline). Press a key for the trial message, answer the questions (2, 2, 2), and read the
   sentence normally. Within about 15 s of hanging up, the dashboard shows the call (calibrating at first).
   *(For a live demo, build up your baseline with 5 normal calls beforehand. These can be calls or uploads under
   one label.)*
5. **Breathless call:** climb stairs for ~2 minutes, call again, press **1** for "more short of breath", and read the
   sentence while still breathless. The patient turns **yellow/red** with reasons like *"Pressed YES for more short
   of breath"* and *"Pauses 60% longer than this patient's baseline on this phone"*. On red, your phone receives
   the nurse SMS. Click **Mark contacted**.
6. **No phone handy?** Use **Demo upload**: upload `worker/demo_audio/normal_*.wav` five times for a patient, then
   `breathless.wav` with Q1 = Yes.

## Validation study

The competition scores **reduction to practice**, so HeartLine comes with a volunteer study (healthy, consenting adults only):

- **Design:** each participant reads the sentence over **3 channels** (a call from a landline or basic phone, a
  call from their cell, and a smartphone voice memo) in **2 states** (rest, and right after ~2 minutes of
  stair climbing as a safe proxy for breathlessness), on **≥ 3 different days**.
- **No telephony account needed ($0):** the volunteer calls the coordinator's phone, which records the call with its
  built-in recorder (iPhone iOS 18.1+ or an Android phone with call recording). The coordinator uploads each recording
  in the **Study** tab and trims it to the read sentence in the browser (waveform + play selection); the trimmed WAV
  goes through the same feature pipeline. This captures real landline and cellular audio for any number of volunteers.
- **Protocol:** [`STUDY_PROTOCOL.md`](STUDY_PROTOCOL.md) covers the ethics/IRB check, consent script, safety screen,
  step-by-step procedure (one stair bout per channel, randomized order, Borg breathlessness rating) and
  the session log ([`study/session_log_template.csv`](study/session_log_template.csv)).
- **Logging:** in the dashboard's **Study** tab, *Add volunteer* by code only (P01…; no names or phone numbers), then *Log a recording* for each one.
- **Analysis** (pre-specified in the protocol):
  ```bash
  cd worker
  python scripts/study_analysis.py --from-supabase --out study_out        # or --sessions log.csv with wav_path
  python scripts/make_figures.py --study-out study_out --figdir figures --upload
  ```
  Outputs: test-retest ICC per channel, cross-channel ICC + Bland–Altman, rest-vs-exertion paired Cohen's d and
  Wilcoxon per channel, a feature ranking ("stable across phones and days but sensitive to breathlessness"), and a
  risk-rule check comparing **per-phone vs single vs pooled baselines** (false alarms on normal days and phone
  switches; detection after exertion). The figures are grayscale and sized for a 2-page brief:
  `fig1_reliability`, `fig2_exertion`, `fig3_alert_rates` (PNG + PDF) and `table1_summary` (CSV/Markdown/LaTeX).
- **Dry run without volunteers:** `python scripts/simulate_study_data.py` generates a clearly labeled
  **simulated** dataset (synthetic audio through simulated landline, cell and smartphone channels).
  Feed it to the same scripts to check the pipeline. Its figures are watermarked "SIMULATED DATA".

## Results summary

**Engineering verification (done):**
- 79 Python tests: feature extraction on synthetic audio with known pause lengths (within 40 ms on simulated
  landline, cell and smartphone channels, with both VADs), breath-noise rejection, quality gate, baseline math,
  per-line separation, risk rules, keypad parsing, the end-to-end pipeline, and ICC checked against Shrout &
  Fleiss (1979). 26 TypeScript tests: TwiML call flow, keypad parsing, phone normalization, sort order, WAV trimming.
- Database migrations applied to a real Postgres 16 with RLS checks: non-nurses see nothing; nurses can't
  forge outbound calls or write call audio; one alert per patient per day.
- Offline pipeline: the seeded 14-day histories behave as designed (trend → yellow then red; phone switch →
  recalibrate, no alarm; noisy call → unusable).

**Simulated study (pipeline check only, NOT evidence):** 12 simulated participants × 3 days × 3 channels × 2 states.
The analysis and figures run end to end. The simulated channels barely change timing features (cross-phone ICC
≈ 0.99), so this dataset **cannot** show whether per-phone baselines reduce false alarms. Only real calls, with
real codecs, phones, rooms and voices, can answer that.

**Volunteer study results:** *to be filled in after data collection* (n, retest ICCs, exertion effect sizes,
false-alarm and detection rates with CIs, from `study_out/summary.json` and `figures/`).

## Design decisions

- **Timing, not voice quality:** pause and rate measures survive narrowband codecs; jitter and shimmer don't.
- **Per-phone baselines:** a landline, a cell phone and a smartphone sound different. Switching phones starts a new
  5-call calibration instead of raising a false alarm (keypad answers still count during calibration).
- **Phone-band normalization:** every input is resampled to 8 kHz and band-passed to 300–3400 Hz before analysis.
- **Breath rejection:** frames far below the recording's speech level, and candidate runs without pitch
  periodicity, are not counted as speech, so audible inhalations don't break pauses in two.
- **Persistence rule:** a one-off voice change earns half points; a change seen on 2 of the last 3 usable calls
  earns full points. This damps one-day noise.
- **Single source of truth for scoring:** all rules live in the Python worker (`config.py`). The web app only stores raw events.
- **Next.js 16 notes:** Cache Components are off (every dashboard page is per-user and live), `proxy.ts` replaces
  middleware, and the dashboard auto-refreshes by polling every 30 s.
- **Studies relax calibration:** the study has fewer calls per phone than the 5-call calibration, so the analysis
  builds baselines from the other days' rest recordings (std floors still apply). This is reported as a deviation.

## Limitations

- **Not validated on heart failure patients.** Healthy volunteers after stair climbing are a proxy; exertional
  breathlessness is not congestion or fluid overload, and the timing changes may differ in size or kind.
- Small feasibility sample; one English sentence; HeartLine cannot check that the patient read the right
  sentence (no speech recognition); speech is affected by colds, fatigue, mood, dentures and hearing.
- Synthetic test audio checks the signal processing, not real-world accuracy.
- Twilio trial and Supabase free tier are **not HIPAA compliant**. Use no real patient data.
- Outbound trial calls require a key press; Vercel Hobby cron runs once a day with up to an hour of jitter; free worker hosts sleep.
- Rule weights and thresholds are prespecified, not fitted to outcomes.

## Next steps

1. Complete the volunteer study and report the results (with CIs) in the brief.
2. A **clinic pilot with IRB approval**: discharged heart failure patients and nurse feedback, comparing alerts with
   weight changes, symptoms, and HF readmissions or ED visits.
3. A **HIPAA-compliant setup**: paid Twilio plan with a signed **BAA**, Supabase (or another host) plan with a BAA,
   audit logging, data-retention policy.
4. Multilingual prompts and sentences; adapt timing for slower baseline speakers; voicemail and no-answer retries;
   accessibility testing with older adults.
