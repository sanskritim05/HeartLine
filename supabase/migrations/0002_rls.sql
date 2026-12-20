-- Row Level Security.
-- Dashboard: authenticated users listed in public.nurses.
-- Worker and Twilio webhooks: service-role key (server-side only), which bypasses RLS.

create or replace function public.is_nurse()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (select 1 from public.nurses n where n.user_id = auth.uid());
$$;

revoke all on function public.is_nurse() from public;
grant execute on function public.is_nurse() to authenticated;

alter table public.nurses           enable row level security;
alter table public.patients         enable row level security;
alter table public.calls            enable row level security;
alter table public.responses        enable row level security;
alter table public.recordings       enable row level security;
alter table public.speech_features  enable row level security;
alter table public.baselines        enable row level security;
alter table public.risk_assessments enable row level security;
alter table public.alerts           enable row level security;
alter table public.study_sessions   enable row level security;

-- A nurse can see their own nurse row (used to check access after login).
drop policy if exists nurses_self_read on public.nurses;
create policy nurses_self_read on public.nurses
  for select to authenticated using (user_id = auth.uid());

-- Nurses: full read on clinical tables.
do $$
declare t text;
begin
  foreach t in array array['patients','calls','responses','recordings','speech_features',
                           'baselines','risk_assessments','alerts','study_sessions']
  loop
    execute format('drop policy if exists %I on public.%I', t || '_nurse_read', t);
    execute format('create policy %I on public.%I for select to authenticated using (public.is_nurse())',
                   t || '_nurse_read', t);
  end loop;
end $$;

-- Nurses: limited writes needed by the dashboard.
drop policy if exists patients_nurse_insert on public.patients;
create policy patients_nurse_insert on public.patients
  for insert to authenticated with check (public.is_nurse());
drop policy if exists patients_nurse_update on public.patients;
create policy patients_nurse_update on public.patients
  for update to authenticated using (public.is_nurse()) with check (public.is_nurse());

-- Demo upload tab creates an upload "call", its recording row and optional keypad answers.
drop policy if exists calls_nurse_insert_upload on public.calls;
create policy calls_nurse_insert_upload on public.calls
  for insert to authenticated with check (public.is_nurse() and direction = 'upload');
drop policy if exists calls_nurse_update_upload on public.calls;
create policy calls_nurse_update_upload on public.calls
  for update to authenticated
  using (public.is_nurse() and direction = 'upload')
  with check (public.is_nurse() and direction = 'upload');
drop policy if exists recordings_nurse_insert on public.recordings;
create policy recordings_nurse_insert on public.recordings
  for insert to authenticated with check (public.is_nurse());
drop policy if exists responses_nurse_insert on public.responses;
create policy responses_nurse_insert on public.responses
  for insert to authenticated with check (public.is_nurse());

-- "Mark contacted" acknowledges alerts.
drop policy if exists alerts_nurse_update on public.alerts;
create policy alerts_nurse_update on public.alerts
  for update to authenticated using (public.is_nurse()) with check (public.is_nurse());

-- Study tab logs sessions.
drop policy if exists study_nurse_insert on public.study_sessions;
create policy study_nurse_insert on public.study_sessions
  for insert to authenticated with check (public.is_nurse());
drop policy if exists study_nurse_delete on public.study_sessions;
create policy study_nurse_delete on public.study_sessions
  for delete to authenticated using (public.is_nurse());
