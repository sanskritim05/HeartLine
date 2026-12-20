-- HeartLine 0004: study volunteers without phone numbers.
-- Research prototype. Not a medical device. Not clinically validated. No real patient data.
--
-- In the volunteer study, a volunteer calls the coordinator's phone, the coordinator records the call
-- with the phone's built-in recorder, and uploads the recording. HeartLine never calls volunteers, so
-- storing their phone numbers would be unnecessary personal data. Real (non-study) patients still need
-- both phone numbers. Safe to run more than once.

alter table public.patients alter column phone_number drop not null;
alter table public.patients alter column nurse_phone drop not null;

alter table public.patients drop constraint if exists patients_phones_required;
alter table public.patients add constraint patients_phones_required
  check (is_study or (phone_number is not null and nurse_phone is not null));

-- One patient row per participant code (P01, P02, ...).
create unique index if not exists patients_study_code_idx on public.patients (name) where is_study;
