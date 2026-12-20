# HeartLine volunteer validation study protocol

> **Research prototype. Not a medical device. Not clinically validated. No real patient data.**
> This study uses consenting healthy adult volunteers only. Mild exertion (stair climbing) is a *safe proxy*
> for breathlessness. It is not heart failure decompensation.

## 1. Purpose

To check, before any clinical use, whether HeartLine's speech **timing** features are:

1. **Repeatable**: similar for the same person at rest on different days (test-retest reliability).
2. **Robust to the phone**: similar for the same person across a landline or basic phone, a cellular call and a smartphone recording (cross-channel agreement).
3. **Sensitive to breathlessness**: they change in a consistent direction after mild exertion.

We also test the **risk rules** themselves: how often voice-only scoring would flag a normal day, a phone
switch, or a post-exertion recording. We compare per-phone baselines with a single baseline and with a
baseline pooled across phones.

## 2. Ethics approval: check before recruiting

Even a small volunteer study can count as human-subjects research if results will be presented or published,
and the competition brief is a presentation. **Before recruiting anyone, ask your institution's IRB (or
faculty advisor) whether this study needs review or an exemption determination.** Follow their decision and
record it here:

- IRB / determination reference: `________________`  Date: `__________`

## 3. Participants

- **Eligible:** adults (18+) who can read the sentence aloud in English and who give consent.
- **Target:** ≥ 10 volunteers × ≥ 3 different days. This is a feasibility sample, so confidence intervals will be
  wide, and we report them instead of claiming precision we don't have.
- **Identity:** each volunteer gets a participant code (`P01`, `P02`, …). Names are never stored in HeartLine,
  in file names or in the session log. Keep the code-to-name key (with consent forms) on paper or in a separate
  encrypted file, and destroy it at the end of the study.

### Exertion safety screen (ask every session, before any stair climbing)

Skip the exertion step (do rest sessions only) if the volunteer answers **yes** to any of the following:

1. Do you have a heart condition, high blood pressure, or any lung condition (including asthma or COPD)?
2. Have you had chest pain, fainting, or dizziness with exercise?
3. Are you pregnant, injured, or have you been told to avoid exertion?
4. Do you feel unwell today?

**Stop immediately** if a volunteer feels chest pain or pressure, dizziness or light-headedness, unusual
shortness of breath, or wants to stop for any reason. Have water and a chair at the stairs. Never leave a
volunteer alone during exertion. Call 911 in an emergency. The exertion is *mild*: a normal walking pace
on stairs for about 2 minutes, never racing. Use the handrail.

## 4. Consent script (read aloud; give a written copy)

> "Thank you for helping test HeartLine, a student research prototype. It is **not** a medical device and will
> not tell you anything about your health. You will read one sentence aloud, at rest and after about two
> minutes of walking up stairs. You'll do this three ways: by calling my phone from a landline or basic
> phone, by calling my phone from your cell phone, and by recording yourself with your smartphone's voice-memo
> app. We'll repeat this on at least three different days. Each session takes about 30 minutes.
>
> I will record the calls with my phone's built-in call recorder. You'll hear an announcement that the call is
> being recorded. We use only the part where you read one fixed sentence: *'Today is a good day to take a walk
> outside with my family.'* The recordings and the timing measures computed from them are stored under a code,
> not your name, on Supabase (a cloud database). This is not set up for medical-grade privacy, so please don't
> say anything personal during the calls. I delete the recordings from my phone after uploading them.
>
> You can skip the stair climbing, stop at any time, or withdraw and have your recordings deleted, with no
> consequences. If you have a heart or lung condition, please do the rest sessions only. Do you have any
> questions? Do you agree to take part?"

Record: participant code, date, verbal + written consent (yes/no), exertion eligible (yes/no).

## 5. Setup

### Once, for the coordinator's phone (the phone that receives and records the calls)

- **iPhone:** iOS 18.1 or later. During a call, tap the **record** button at the top left of the call screen.
  Both people hear an announcement. The recording is saved in the **Notes** app (folder *Call Recordings*).
  If the button is missing, check **Settings → Apps → Phone → Call Recording**.
- **Android:** use the Phone app's built-in recorder if it has one (varies by maker and country).
- Use the **same coordinator phone for every session and every volunteer**. It is part of the recording
  chain, so changing it mid-study would add a difference that isn't the volunteer.
- Test once with a friend: record a call, save the audio to your computer (iPhone Notes: open the recording's
  **⋯** menu → **Save Audio to Files**, or share it by AirDrop), and log it in the dashboard (§6.C). Check
  that features appear and the SNR is above 10 dB.

### Once, per volunteer

1. In the dashboard **Study** tab, **Add volunteer** with their participant code only (e.g. `P01`). HeartLine
   doesn't store volunteers' names or phone numbers.
2. Ask them to bring, on each session day, a **landline or basic phone** (or arrange to use one) and their
   **cell phone**. Show them how to make a voice memo on their smartphone and send it to you as a file
   (AirDrop, Messages or email). WAV or m4a both work.

## 6. Session procedure (repeat on ≥ 3 different days, ideally at a similar time of day)

Environment: the volunteer in a quiet indoor room, the same room each day if possible, handset held normally
(no speakerphone). **The coordinator must be in a different room with the door closed.** Otherwise the
coordinator's phone also picks up the volunteer's voice through the air, and the recording is no longer pure
phone-line audio.

**Channel order:** randomize the order of the three channels at the start of each session (e.g. roll a die
or use the order printed in the session log), and use the same order for the rest and exertion blocks.
Write down the **clock time** of every recording in the paper/CSV log; you'll use it to match files later.

### A. Rest block
1. The volunteer sits quietly for **5 minutes**.
2. For each channel, in the session's order:
   - **landline**: the volunteer calls the coordinator's phone from the landline or basic phone.
   - **cell**: the volunteer calls the coordinator's phone from their cell phone.
   - For both calls: the coordinator starts the call recorder, waits for the announcement to finish, says
     "Please read the sentence when you're ready", then **taps Mute and stays silent**. The volunteer reads the
     sentence once at a normal pace. The coordinator unmutes, says thanks, stops the recording, and hangs up.
     If the volunteer misreads, have them read it again in the same call and note it.
   - **smartphone_local**: the volunteer records the sentence once in their voice-memo app and sends you the file.
3. Ask for a **breathlessness rating (Borg CR10, 0–10)** after each recording and write it down.

### B. Exertion block (only if the safety screen allows)
Recovery from mild exertion is quick, so do **one stair bout per channel**:
1. Walk up and down stairs at a comfortable pace for **~2 minutes**.
2. **Immediately** make that channel's recording (call or voice memo). Aim for the reading to start within 60 s.
   Write down `secs_after_exertion` (end of climbing to the start of reading) and the Borg rating.
3. Sit and rest until breathing is back to normal (**at least 5 minutes**) before the next bout.

### C. Upload and log (after the session, same day)
1. Save the recordings to your computer (iPhone Notes → **⋯** → **Save Audio to Files**, or AirDrop).
2. Dashboard **Study** tab → **Log a recording**, one per recording: volunteer, session day, state, channel,
   **Upload a recording file**, then choose the file.
3. **Trim to the sentence:** the waveform shows the whole call. Click the waveform (or type times) to keep only
   the volunteer reading the sentence: no announcement, no "hello", no coordinator voice. Use **Play
   selection** to check, then fill in device, Borg, seconds after stairs and notes, and **Log recording**.
   Trim consistently: start just before the first word and stop just after the last word, with less than about
   half a second of silence on each side (the analysis ignores silence at the edges, but long edges with noise
   or breathing can add errors).
4. Speech features appear in the sessions table within about a minute (the worker must be running). If a row
   shows no features or SNR below 10 dB, check the trim, and if needed re-record on another day.
5. After checking that every recording is logged, **delete the recordings from the coordinator's phone**
   (and ask volunteers to delete their voice memos).

## 7. Session log (CSV)

Keep `study/session_log_template.csv` (copy per study). One row per recording:

| column | meaning |
|---|---|
| participant_code | P01… |
| session_day | 1, 2, 3… (different calendar days) |
| date | YYYY-MM-DD |
| channel | `landline`, `cell`, `smartphone_local` |
| state | `rest` or `exertion` |
| order_in_session | 1–6 |
| device | short description, e.g. "cordless landline → coordinator iPhone call recording", "Android cell call → coordinator iPhone call recording", "iPhone voice memo" (no serial numbers) |
| secs_after_exertion | exertion only |
| borg_breathlessness | 0–10 |
| call_id_or_file | recording file name (or the clock time, to match it later) |
| wav_path | optional local copy, relative to the CSV (lets you analyze offline) |
| notes | anything unusual (background noise, misread words, re-read in the same call). No personal information. |
| source | `volunteer` |

## 8. Data handling

- Audio: trimmed recordings go to a private Supabase Storage bucket; only nurse/coordinator accounts can play them.
- iPhone call recordings live in the Notes app, which may sync to iCloud. Delete them from the phone (and from
  Notes' *Recently Deleted* folder) once they are logged.
- Delete a volunteer's data on request: delete their patient record in Supabase (cascades to calls, features
  and sessions) and their files under `recordings/uploads/<patient id>/`.
- At the end of the study, export the analysis tables and delete the raw audio unless consent covered keeping it.

## 9. Pre-specified analysis (run `worker/scripts/study_analysis.py`)

Fixed before collecting data, to avoid tuning the method to the results:

- **Features:** speech rate, articulation rate, mean pause, pause count, pause ratio, longest pause,
  mean phrase length, voiced ratio (timing only; no jitter/shimmer).
- **Test-retest:** ICC(A,1) across days, rest sessions, separately per channel; 95% bootstrap CI.
- **Cross-channel:** ICC(C,1) (consistency, which matters for per-phone baselines) and ICC(A,1) (absolute
  agreement, which matters for a pooled baseline) on participant-level rest means; Bland–Altman bias and
  limits of agreement per channel pair.
- **Exertion effect:** per channel, paired Cohen's d_z and Wilcoxon signed-rank on participant-level
  (exertion − rest) differences; also the shift in units of each person's day-to-day SD (≈ the z-score HeartLine sees).
- **Selection criteria:** retest ICC ≥ 0.5, cross-phone consistency ICC ≥ 0.5, exertion d ≥ 0.8 on every
  channel, same direction on every channel.
- **Risk-rule check (voice only, keypad held at "no"):** leave-one-day-out baselines from the other days' rest
  recordings. Report flag rates for normal days, phone switches and exertion under per-phone, single and
  pooled baselines, with Wilson 95% CIs, for both "sustained change" and "single day" (persistence rule applied).
  Because the study has fewer calls than HeartLine's 5-call calibration, the minimum is relaxed (std floors
  still apply). This deviation is reported.
- **Manipulation check:** Borg rating rest vs exertion.

```bash
cd worker
python scripts/study_analysis.py --from-supabase --out study_out
python scripts/make_figures.py --study-out study_out --figdir figures --upload
```

## 10. Limitations to state in the brief

Healthy volunteers after stairs are not heart-failure patients; exertional breathlessness differs from
congestion and fluid overload; a small sample; one sentence in English. Phone-call recordings were captured
on one receiving phone's built-in call recorder (the same phone for all sessions) and trimmed by hand, not
through HeartLine's automated phone line, so the recording chain differs from deployment (Twilio's recording).
Neither setup is HIPAA compliant. The next step is a clinic pilot with IRB approval, a HIPAA-compliant setup
(paid telephony with a BAA, a Supabase plan covered by a BAA) and clinical outcomes.
