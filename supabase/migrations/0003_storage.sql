-- Private storage buckets.
--   recordings: call audio (calls/<call_id>.wav) and demo/study uploads (uploads/...)
--   study:      generated study figures and tables (figures/...)

insert into storage.buckets (id, name, public)
values ('recordings', 'recordings', false), ('study', 'study', false)
on conflict (id) do nothing;

drop policy if exists "nurses read recordings" on storage.objects;
create policy "nurses read recordings" on storage.objects
  for select to authenticated
  using (bucket_id in ('recordings', 'study') and public.is_nurse());

drop policy if exists "nurses upload demo audio" on storage.objects;
create policy "nurses upload demo audio" on storage.objects
  for insert to authenticated
  with check (bucket_id = 'recordings' and (storage.foldername(name))[1] = 'uploads' and public.is_nurse());
