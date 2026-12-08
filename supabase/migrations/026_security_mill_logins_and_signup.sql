-- 026: security fixes
-- 1. Mills App logins (role 'mill') no longer read or change Loads data (loads, sawmill
--    allocations, items, piece tallies, photos and weigh slips, "checked" marks) or the
--    lorry-files storage bucket. The Mills App never uses these; only the database rules allowed it.
-- 2. A new sign-up can no longer make itself owner when no owner is active. Every new login
--    starts as an inactive staff member until the owner turns it on in Team. (Only the first
--    login of a brand-new empty database becomes owner, for first setup.)
begin;

create or replace function public.is_loads_member() returns boolean
  language sql stable security definer set search_path to ''
as $$
  select exists (select 1 from public.profiles
                 where id = (select auth.uid()) and active and role <> 'mill');
$$;
revoke all on function public.is_loads_member() from public;
grant execute on function public.is_loads_member() to authenticated, service_role;

alter policy "add allocations" on public.load_allocations
  with check ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_allocations.load_id)))));
alter policy "delete allocations" on public.load_allocations
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_allocations.load_id)))));
alter policy "edit allocations" on public.load_allocations
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_allocations.load_id)))))
  with check (( SELECT public.is_loads_member() AS is_member));
alter policy "read allocations" on public.load_allocations
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_allocations.load_id)))));
alter policy "add files" on public.load_files
  with check ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_files.load_id)))));
alter policy "read files" on public.load_files
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_files.load_id))) AND ((kind <> 'Final weigh slip'::text) OR ( SELECT public.has_perm('finance'::text) AS has_perm))));
alter policy "remove own files or owner" on public.load_files
  using ((( SELECT public.is_owner() AS is_owner) OR ((created_by = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_loads_member() AS is_member))));
alter policy "add items" on public.load_lines
  with check ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_lines.load_id)))));
alter policy "delete items" on public.load_lines
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_lines.load_id)))));
alter policy "edit items" on public.load_lines
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_lines.load_id)))))
  with check (( SELECT public.is_loads_member() AS is_member));
alter policy "read items" on public.load_lines
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_lines.load_id)))));
alter policy "my checks: add" on public.load_reviews
  with check (((user_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_loads_member() AS is_member)));
alter policy "add tallies" on public.load_tallies
  with check ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_tallies.load_id)))));
alter policy "delete tallies" on public.load_tallies
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_tallies.load_id)))));
alter policy "edit tallies" on public.load_tallies
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_tallies.load_id)))))
  with check (( SELECT public.is_loads_member() AS is_member));
alter policy "read tallies" on public.load_tallies
  using ((( SELECT public.is_loads_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_tallies.load_id)))));
alter policy "add loads" on public.loads
  with check ((( SELECT public.is_loads_member() AS is_member) AND ((truck_stage <> ALL (ARRAY['planning'::text, 'truck_fixed'::text])) OR ( SELECT public.has_perm('plan'::text) AS has_perm))));
alter policy "edit visible loads" on public.loads
  using ((( SELECT public.is_loads_member() AS is_member) AND ((truck_stage <> ALL (ARRAY['planning'::text, 'truck_fixed'::text])) OR ( SELECT public.has_perm('plan'::text) AS has_perm))))
  with check ((( SELECT public.is_loads_member() AS is_member) AND ((truck_stage <> ALL (ARRAY['planning'::text, 'truck_fixed'::text])) OR ( SELECT public.has_perm('plan'::text) AS has_perm))));
alter policy "read visible loads" on public.loads
  using ((( SELECT public.is_loads_member() AS is_member) AND ((truck_stage <> ALL (ARRAY['planning'::text, 'truck_fixed'::text])) OR ( SELECT public.has_perm('plan'::text) AS has_perm))));
alter policy "members add sawmills" on public.sawmills
  with check (( SELECT public.is_loads_member() AS is_member));
alter policy "lorry files: members read" on storage.objects
  using (((bucket_id = 'lorry-files'::text) AND ( SELECT public.is_loads_member() AS is_member) AND ((name !~~ 'expenses/%'::text) OR ( SELECT public.has_perm('expenses'::text) AS has_perm) OR ( SELECT public.has_perm('finance'::text) AS has_perm)) AND ((name !~~ 'final/%'::text) OR ( SELECT public.has_perm('finance'::text) AS has_perm))));
alter policy "lorry files: members upload" on storage.objects
  with check (((bucket_id = 'lorry-files'::text) AND ( SELECT public.is_loads_member() AS is_member)));
alter policy "lorry files: owner or uploader deletes" on storage.objects
  using (((bucket_id = 'lorry-files'::text) AND (( SELECT public.is_owner() AS is_owner) OR ((owner = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_loads_member() AS is_member)))));

create or replace function public.v2_mark_checked(p_load_ids bigint[]) returns void
  language plpgsql security definer set search_path to ''
as $function$
begin
  if not public.is_loads_member() then raise exception 'not allowed'; end if;
  insert into public.load_reviews (load_id, user_id, reviewed_at)
  select l.id, auth.uid(), now() from public.loads l where l.id = any (p_load_ids)
  on conflict (load_id, user_id) do update set reviewed_at = excluded.reviewed_at;
end $function$;

create or replace function public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean default false) returns void
  language plpgsql security definer set search_path to ''
as $function$
declare st text;
begin
  if not public.is_loads_member() then raise exception 'not allowed'; end if;
  if coalesce(trim(p_message), '') = '' then raise exception 'Write the update first.'; end if;
  if p_admin_only and not public.has_perm('finance') then raise exception 'not allowed'; end if;
  select truck_stage into st from public.loads where id = p_load;
  if st is null then raise exception 'Load not found.'; end if;
  if st in ('planning','truck_fixed') and not public.has_perm('plan') then raise exception 'not allowed'; end if;
  insert into public.activity (load_id, entity, entity_id, action, changes, reason, truck_stage, visibility, actor)
  values (p_load, 'note', null, 'note', null, left(trim(p_message), 2000), st,
          case when p_admin_only then 'finance' else 'all' end, auth.uid());
  perform public.v2_touch(p_load);
end $function$;

create or replace function public.handle_new_user() returns trigger
  language plpgsql security definer set search_path to ''
as $$
declare
  first_ever boolean;
begin
  -- Only the very first login of a brand-new, empty database becomes owner (first setup).
  -- After that a new login is always an inactive staff member, even if no owner is active.
  select not exists (select 1 from public.profiles) into first_ever;
  insert into public.profiles (id, email, full_name, role, active)
  values (new.id, new.email, coalesce(new.raw_user_meta_data->>'full_name', ''),
          case when first_ever then 'owner' else 'staff' end, first_ever);
  return new;
end $$;

commit;
