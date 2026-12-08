-- TimberTrack (Aditya Traders): complete database for app version 3.21.
--
-- Builds everything from scratch on a new Supabase project:
--   tables, views, row-level security, triggers, permission helpers,
--   lookup lists (wood types, expense categories, settings),
--   the sign-up hook on auth.users, and the private "lorry-files" storage bucket.
--
-- Run once: Supabase Dashboard -> SQL Editor -> paste this file -> Run.
-- Then deploy supabase/functions/team-admin (the login service).
--
-- Generated with pg_dump from the database the tests run against (version 3.15),
-- so it matches the live app. Runs as one transaction.

begin;

--
-- PostgreSQL database dump
--

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: approve_password_reset(bigint); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.approve_password_reset(p_id bigint) RETURNS text
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare r public.password_resets; code text;
begin
  if not public.is_owner() then raise exception 'Only the owner can approve a password reset.' using errcode = 'P0001'; end if;
  select * into r from public.password_resets where id = p_id for update;
  if r.id is null or r.status not in ('pending', 'approved') then raise exception 'This request is closed. Ask them to tap Forgot password again.' using errcode = 'P0001'; end if;
  if r.profile_id = auth.uid() then raise exception 'Another owner must approve your own reset.' using errcode = 'P0001'; end if;
  code := lpad((('x' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 8))::bit(32)::bigint % 1000000)::text, 6, '0');
  update public.password_resets set status = 'approved', approved_by = auth.uid(), approved_at = now(), expires_at = now() + interval '30 minutes',
         attempts = 0, code_hash = encode(sha256(convert_to(code || ':' || r.id, 'UTF8')), 'hex')
   where id = r.id;
  return code;
end $$;

--
-- Name: cancel_password_reset(bigint); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.cancel_password_reset(p_id bigint) RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
begin
  if not public.is_owner() then raise exception 'Only the owner can close a password request.' using errcode = 'P0001'; end if;
  update public.password_resets set status = 'cancelled', done_at = now() where id = p_id and status in ('pending', 'approved');
end $$;

--
-- Name: handle_new_user(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.handle_new_user() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare
  has_owner boolean;
begin
  select exists (select 1 from public.profiles where role = 'owner' and active)
    into has_owner;
  insert into public.profiles (id, email, full_name, role, active)
  values (new.id, new.email,
          coalesce(new.raw_user_meta_data->>'full_name', ''),
          case when has_owner then 'staff' else 'owner' end,
          not has_owner);
  return new;
end $$;

--
-- Name: has_perm(text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.has_perm(p text) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select exists (select 1 from public.profiles pr
                  where pr.id = (select auth.uid()) and pr.active
                    and (pr.role = 'owner'
                         or (not (pr.role = 'mill' and p not in ('mill', 'mill_att'))
                             and case p when 'plan' then pr.perm_plan when 'finance' then pr.perm_finance
                                        when 'expenses' then pr.perm_expenses when 'people' then pr.perm_people
                                        when 'rates' then pr.perm_rates when 'mill' then pr.perm_mill
                                        when 'mill_att' then pr.perm_mill_att else false end)));
$$;

--
-- Name: is_admin(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.is_admin() RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$ select public.has_perm('finance'); $$;

--
-- Name: is_member(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.is_member() RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select exists (select 1 from public.profiles
                 where id = (select auth.uid()) and active);
$$;

--
-- Name: is_owner(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.is_owner() RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select exists (select 1 from public.profiles
                 where id = (select auth.uid()) and active and role = 'owner');
$$;

--
-- Name: jsonb_diff(jsonb, jsonb, text[]); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.jsonb_diff(o jsonb, n jsonb, skip text[]) RETURNS jsonb
    LANGUAGE sql IMMUTABLE
    SET search_path TO ''
    AS $$
  select coalesce(jsonb_object_agg(k, jsonb_build_array(o -> k, n -> k)), '{}'::jsonb)
  from jsonb_object_keys(n) as k
  where k <> all (skip) and (o -> k) is distinct from (n -> k);
$$;

--
-- Name: password_reset_redeem(text, text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.password_reset_redeem(p_login text, p_code text) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare pid uuid; r public.password_resets; bad constant jsonb := '{"ok": false, "error": "Wrong code, or the code has expired."}';
begin
  select pr.id into pid from public.profiles pr where lower(pr.email) = lower(trim(p_login)) and pr.active;
  if pid is null then return bad; end if;
  select * into r from public.password_resets where profile_id = pid and status = 'approved' order by approved_at desc limit 1 for update;
  if r.id is null or r.expires_at < now() then return bad; end if;
  if r.attempts >= 5 then
    update public.password_resets set status = 'cancelled', done_at = now() where id = r.id;
    return '{"ok": false, "error": "Too many wrong tries. Ask the owner for a new code."}';
  end if;
  if r.code_hash is distinct from encode(sha256(convert_to(trim(p_code) || ':' || r.id, 'UTF8')), 'hex') then
    update public.password_resets set attempts = attempts + 1 where id = r.id;
    return bad;
  end if;
  update public.password_resets set status = 'used', done_at = now() where id = r.id;
  return jsonb_build_object('ok', true, 'profile_id', pid);
end $$;

--
-- Name: request_password_reset(text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.request_password_reset(p_login text) RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare pid uuid; n int;
begin
  select pr.id into pid from public.profiles pr where lower(pr.email) = lower(trim(p_login)) and pr.active;
  if pid is null then return; end if;
  -- an open request already: nothing new; and at most 5 a day
  if exists (select 1 from public.password_resets r where r.profile_id = pid and r.status in ('pending', 'approved')
               and r.requested_at > now() - interval '24 hours' and (r.status = 'pending' or r.expires_at > now())) then return; end if;
  select count(*) into n from public.password_resets r where r.profile_id = pid and r.requested_at > now() - interval '24 hours';
  if n >= 5 then return; end if;
  insert into public.password_resets (profile_id) values (pid);
end $$;

--
-- Name: size_grade_for(numeric); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.size_grade_for(len numeric) RETURNS text
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select case
    when len is null then null
    when len < coalesce((select value from public.app_settings where key = 'size_small_below_ft'), 3) then 'small'
    when len >= coalesce((select value from public.app_settings where key = 'size_large_from_ft'), 5) then 'large'
    else 'medium' end;
$$;

--
-- Name: v2_alloc_rules(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_alloc_rules() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare st text; lid bigint := coalesce(new.load_id, old.load_id);
begin
  select truck_stage into st from public.loads where id = lid;
  if auth.uid() is not null and st in ('in_transit','delivered','completed') and not public.v2_office() then
    raise exception 'This truck has left. Only the owner or accountant can change it now.' using errcode = 'P0001';
  end if;
  if auth.uid() is not null and st = 'cancelled' and not public.has_perm('plan') then
    raise exception 'This load was cancelled by the owner. Only the owner can change it.' using errcode = 'P0001';
  end if;
  if st in ('loaded','in_transit','delivered','completed') and tg_op in ('INSERT','DELETE') then
    raise exception 'This load is already %. Move it back to Under loading first to change its sawmills.', replace(st, '_', ' ') using errcode = 'P0001';
  end if;
  if tg_op = 'INSERT' and st not in ('planning','truck_fixed') and public.v2_setting('driver_photo_required') = 1 and not public.v2_has_driver_photo(lid) then
    raise exception 'Driver photo with truck is mandatory.' using errcode = 'P0001';
  end if;
  if tg_op = 'UPDATE' and new.load_id <> old.load_id then raise exception 'An allocation cannot move to another load.' using errcode = 'P0001'; end if;
  if tg_op = 'INSERT' and nullif(trim(new.owner_name), '') is null and public.v2_office() then
    select contact_name into new.owner_name from public.sawmill_contacts where sawmill_id = new.sawmill_id;
  end if;
  if tg_op in ('INSERT','UPDATE') and nullif(trim(new.owner_name), '') is not null then
    insert into public.sawmill_contacts (sawmill_id, contact_name) values (new.sawmill_id, trim(new.owner_name))
      on conflict (sawmill_id) do update set contact_name = excluded.contact_name
      where public.sawmill_contacts.contact_name is null;
  end if;
  if tg_op = 'INSERT' and st = 'under_loading' and new.reached_at is null then
    new.reached_at := now();   -- a sawmill is added when the truck is there (app 3.5: no separate "Truck reached" step)
  end if;
  return coalesce(new, old);
end $$;

--
-- Name: v2_bill_gst(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_bill_gst() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO ''
    AS $$
begin
  if new.gst_mode = 'none' then new.gst_rate := null; new.gst_amount := 0;
  elsif new.gst_mode in ('cgst_sgst', 'igst') and new.gst_rate is not null then
    new.gst_amount := round(greatest(coalesce(new.sale_qty, 0) * coalesce(new.sale_rate, 0) + coalesce(new.sale_adjustment, 0), 0) * new.gst_rate / 100, 2);
  end if;
  return new;
end $$;

--
-- Name: v2_contact_stamp(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_contact_stamp() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO ''
    AS $$ begin new.updated_at := now(); new.updated_by := coalesce(auth.uid(), new.updated_by); return new; end $$;

--
-- Name: v2_day_history(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_day_history() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare r jsonb := to_jsonb(coalesce(new, old));
begin
  if tg_op = 'UPDATE' and (to_jsonb(new) - 'updated_at' - 'updated_by') = (to_jsonb(old) - 'updated_at' - 'updated_by') then return new; end if;
  insert into public.attendance_history (entity, entity_id, person_id, day, action, old_row, new_row)
  values (tg_table_name, (r->>'id')::bigint, (r->>'person_id')::uuid, (r->>'day')::date, lower(tg_op),
          case when tg_op <> 'INSERT' then to_jsonb(old) end, case when tg_op <> 'DELETE' then to_jsonb(new) end);
  return coalesce(new, old);
end $$;

--
-- Name: v2_day_rules(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_day_rules() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare today date := public.v2_today();
begin
  if not public.is_owner() then
    if tg_op in ('INSERT', 'UPDATE') and new.person_id is distinct from auth.uid() then
      raise exception 'You can only fill in your own day.' using errcode = 'P0001';
    end if;
    if tg_op = 'INSERT' and new.day <> today then
      raise exception 'You can only fill in today. Ask the owner to correct an earlier day.' using errcode = 'P0001';
    end if;
    if tg_op in ('UPDATE', 'DELETE') and (old.day <> today or (tg_op = 'UPDATE' and new.day <> old.day)) then
      raise exception 'Only today''s entry can be changed. Ask the owner to correct an earlier day.' using errcode = 'P0001';
    end if;
    if tg_table_name = 'attendance' and tg_op in ('INSERT', 'UPDATE') then
      if new.overtime and (tg_op = 'INSERT' or not old.overtime) then
        raise exception 'Only the owner marks overtime.' using errcode = 'P0001';
      end if;
    end if;
  end if;
  if tg_op = 'UPDATE' then
    new.updated_at := now(); new.updated_by := coalesce(auth.uid(), new.updated_by);
    if tg_table_name = 'attendance' then
      if new.mark is distinct from old.mark and old.person_id = auth.uid() then new.marked_at := now(); end if;
    end if;
  end if;
  return coalesce(new, old);
end $$;

--
-- Name: v2_expense_rules(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_expense_rules() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
begin
  if new.allocation_id is not null and not exists (select 1 from public.load_allocations where id = new.allocation_id and load_id = new.load_id) then
    raise exception 'This sawmill is not on this load.' using errcode = 'P0001';
  end if;
  return new;
end $$;

--
-- Name: v2_file_rules(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_file_rules() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
begin
  if new.kind = 'Weigh slip' and new.allocation_id is null then
    raise exception 'Choose the sawmill this weigh slip belongs to.' using errcode = 'P0001';
  end if;
  if new.allocation_id is not null and not exists (select 1 from public.load_allocations where id = new.allocation_id and load_id = new.load_id) then
    raise exception 'This sawmill is not on this load.' using errcode = 'P0001';
  end if;
  if new.kind = 'Final weigh slip' then
    if not public.is_owner() then
      raise exception 'Only the owner uploads the final weigh slip.' using errcode = '42501';
    end if;
    if new.storage_path not like 'final/%' then
      raise exception 'The final weigh slip is kept in its own folder.' using errcode = 'P0001';
    end if;
    if not exists (select 1 from public.loads where id = new.load_id and truck_stage in ('in_transit','delivered','completed')) then
      raise exception 'The final weigh slip is added once the truck is dispatched (In transit) or delivered.' using errcode = 'P0001';
    end if;
  end if;
  return new;
end $$;

--
-- Name: v2_has_driver_photo(bigint); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_has_driver_photo(p_load bigint) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select exists (select 1 from public.load_files where load_id = p_load and kind = 'Driver with truck');
$$;

--
-- Name: v2_is_major(text, text, jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_is_major(p_entity text, p_action text, p_changes jsonb) RETURNS boolean
    LANGUAGE sql IMMUTABLE
    SET search_path TO ''
    AS $$
  select coalesce(case
    when p_action = 'note' then true
    when p_entity in ('load_costs','line_prices','sawmill_rates','load_billing','payments') then true
    when p_entity = 'loads' then p_action = 'stage' and (p_changes->'truck_stage'->>1) = 'completed'
    else false end, false);
$$;

--
-- Name: v2_item_alloc(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_item_alloc() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare a record;
begin
  select load_id, sawmill_id into a from public.load_allocations where id = new.allocation_id;
  if not found then raise exception 'Sawmill allocation not found.' using errcode = 'P0001'; end if;
  new.load_id := a.load_id; new.sawmill_id := a.sawmill_id;
  return new;
end $$;

--
-- Name: v2_keeper(bigint); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_keeper(p_vehicle bigint) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$ select public.is_member() and exists (select 1 from public.vehicles v where v.id = p_vehicle and v.active and v.keeper_id = (select auth.uid())); $$;

--
-- Name: v2_line_rules(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_line_rules() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare st text;
begin
  select truck_stage into st from public.loads where id = coalesce(new.load_id, old.load_id);
  if auth.uid() is not null and st in ('in_transit','delivered','completed') and not public.v2_office() then
    raise exception 'This truck has left. Only the owner or accountant can change it now.' using errcode = 'P0001';
  end if;
  if auth.uid() is not null and st = 'cancelled' and not public.has_perm('plan') then
    raise exception 'This load was cancelled by the owner. Only the owner can change it.' using errcode = 'P0001';
  end if;
  if st in ('loaded','in_transit','delivered','completed') then
    if tg_op = 'INSERT' or tg_op = 'DELETE' or new.line_status <> 'done' then
      raise exception 'This load is already %. Move it back to Under loading first to change its mill lines.', replace(st, '_', ' ')
        using errcode = 'P0001';
    end if;
  end if;
  if coalesce(current_setting('app.tally_write', true), '') <> '1' then
    if tg_op = 'INSERT' and new.tally_id is not null then
      raise exception 'Items from a piece tally are made by the tally.' using errcode = 'P0001';
    end if;
    if tg_op = 'UPDATE' and (old.tally_id is not null or new.tally_id is not null)
       and (new.quantity, new.pieces, new.size_grade, new.wood_type, new.unit, new.tally_id, new.allocation_id, new.dimensions, new.length_ft, new.details)
           is distinct from (old.quantity, old.pieces, old.size_grade, old.wood_type, old.unit, old.tally_id, old.allocation_id, old.dimensions, old.length_ft, old.details) then
      raise exception 'This item comes from the piece tally. Change the tally instead.' using errcode = 'P0001';
    end if;
    if tg_op = 'DELETE' and old.tally_id is not null
       and exists (select 1 from public.load_tallies where id = old.tally_id)
       and exists (select 1 from public.load_allocations where id = old.allocation_id) then
      raise exception 'This item comes from the piece tally. Remove the tally instead.' using errcode = 'P0001';
    end if;
  end if;
  if tg_op <> 'DELETE' and new.size_grade is null and new.length_ft is not null
     and coalesce((select value from public.app_settings where key = 'size_auto'), 0) = 1 then
    new.size_grade := public.size_grade_for(new.length_ft);
  end if;
  return coalesce(new, old);
end $$;

--
-- Name: v2_log(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_log() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare
  skip  text[] := array['id','created_at','created_by','updated_at','updated_by','change_reason'];
  o     jsonb := case when tg_op <> 'INSERT' then to_jsonb(old) end;
  n     jsonb := case when tg_op <> 'DELETE' then to_jsonb(new) end;
  rec   jsonb := coalesce(n, o);
  lid   bigint;
  d     jsonb;
  act   text := lower(tg_op);
  st    text;
begin
  if tg_table_name = 'loads' then lid := (rec->>'id')::bigint;
  elsif tg_table_name = 'line_prices' then
    select load_id into lid from public.load_lines where id = (rec->>'line_id')::bigint;
  else lid := (rec->>'load_id')::bigint;
  end if;

  if tg_op = 'UPDATE' then
    d := public.jsonb_diff(o, n, skip);
    if d = '{}'::jsonb then return new; end if;
    if tg_table_name = 'loads' and d ? 'truck_stage' then act := 'stage'; end if;
  elsif tg_op = 'INSERT' then
    d := jsonb_strip_nulls(n) - skip;
  else
    d := jsonb_strip_nulls(o) - skip;
  end if;

  select truck_stage into st from public.loads where id = lid;
  if st is null and tg_table_name = 'loads' then st := rec->>'truck_stage'; end if;

  insert into public.activity (load_id, entity, entity_id, action, changes, reason, truck_stage, visibility, actor)
  values (lid, tg_table_name, coalesce(rec->>'id', rec->>'line_id', rec->>'load_id'), act, d,
          nullif(trim(coalesce(n->>'change_reason', '')), ''), st, tg_argv[0], auth.uid());
  perform public.v2_touch(lid);
  return coalesce(new, old);
end $$;

--
-- Name: v2_mark_checked(bigint[]); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_mark_checked(p_load_ids bigint[]) RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
begin
  if not public.is_member() then raise exception 'not allowed'; end if;
  insert into public.load_reviews (load_id, user_id, reviewed_at)
  select l.id, auth.uid(), now() from public.loads l where l.id = any (p_load_ids)
  on conflict (load_id, user_id) do update set reviewed_at = excluded.reviewed_at;
end $$;

--
-- Name: v2_mill_book(bigint); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_mill_book(p_unit bigint) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select public.is_member() and (public.is_owner() or public.v2_office()
         or ((public.has_perm('mill') or public.has_perm('mill_att')) and p_unit is not null and p_unit = public.v2_my_unit()));
$$;

--
-- Name: v2_mill_day_check(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_mill_day_check() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare missing text[] := '{}';
begin
  if new.holiday then return new; end if;
  if not new.att_none and exists (select 1 from public.mill_workers w where w.unit_id = new.unit_id and w.active
                                    and not exists (select 1 from public.mill_attendance a where a.worker_id = w.id and a.day = new.day)) then
    missing := array_append(missing, 'attendance');
  end if;
  if not new.att_none and not exists (select 1 from public.mill_workers w where w.unit_id = new.unit_id and w.active)
     and not exists (select 1 from public.mill_labour l where l.unit_id = new.unit_id and l.day = new.day) then
    missing := array_append(missing, 'attendance');
  end if;
  if not new.prod_none and not exists (select 1 from public.mill_production x where x.unit_id = new.unit_id and x.day = new.day) then missing := array_append(missing, 'production'); end if;
  if not new.in_none and not exists (select 1 from public.mill_incoming x where x.unit_id = new.unit_id and x.day = new.day) then missing := array_append(missing, 'incoming loads'); end if;
  if not new.out_none and not exists (select 1 from public.mill_outgoing x where x.unit_id = new.unit_id and x.day = new.day) then missing := array_append(missing, 'outgoing loads'); end if;
  if not new.cash_none and not exists (select 1 from public.mill_cash x where x.unit_id = new.unit_id and x.day = new.day)
     and not exists (select 1 from public.mill_outgoing x where x.unit_id = new.unit_id and x.day = new.day and x.amount_received > 0) then
    missing := array_append(missing, 'cash book');
  end if;
  if cardinality(missing) > 0 then
    raise exception 'Fill in or mark "No data" for: %.', array_to_string(array(select distinct unnest(missing)), ', ') using errcode = 'P0001';
  end if;
  return new;
end $$;

--
-- Name: v2_mill_day_open(bigint, date); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_mill_day_open(p_unit bigint, p_day date) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select p_day = public.v2_today()
      or (public.v2_mill_window(p_day)
          and not exists (select 1 from public.mill_days d where d.unit_id = p_unit and d.day = p_day));
$$;

--
-- Name: FUNCTION v2_mill_day_open(p_unit bigint, p_day date); Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON FUNCTION public.v2_mill_day_open(p_unit bigint, p_day date) IS 'Mill staff may fill this mill''s day: today, or an earlier unsaved day within mill_days_back.';

--
-- Name: v2_mill_history(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_mill_history() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare r jsonb := to_jsonb(coalesce(new, old));
begin
  if tg_op = 'UPDATE' and (to_jsonb(new) - 'updated_at' - 'updated_by') = (to_jsonb(old) - 'updated_at' - 'updated_by') then return new; end if;
  insert into public.mill_history (entity, entity_id, day, action, old_row, new_row)
  values (tg_table_name, (r->>'id')::bigint, (r->>'day')::date, lower(tg_op),
          case when tg_op <> 'INSERT' then to_jsonb(old) end, case when tg_op <> 'DELETE' then to_jsonb(new) end);
  return coalesce(new, old);
end $$;

--
-- Name: v2_mill_role_perms(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_mill_role_perms() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO ''
    AS $$
begin
  if new.role = 'mill' then
    new.perm_plan := false; new.perm_finance := false; new.perm_expenses := false; new.perm_rates := false; new.perm_people := false;
  end if;
  return new;
end $$;

--
-- Name: FUNCTION v2_mill_role_perms(); Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON FUNCTION public.v2_mill_role_perms() IS 'A Mill staff login keeps only the Mill permissions (3.18.1).';

--
-- Name: v2_mill_rules(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_mill_rules() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare today date := public.v2_today(); free boolean; book boolean; u_old bigint; u_new bigint;
begin
  if auth.uid() is null then return coalesce(new, old); end if;   -- server-side
  free := public.is_owner() or (tg_table_name = 'mill_expenses' and public.v2_office());
  book := tg_table_name in ('mill_attendance', 'mill_production', 'mill_incoming', 'mill_outgoing', 'mill_cash', 'mill_labour', 'mill_days');
  if not free and book then
    -- The day book (3.19): today, or an earlier day that is not saved, up to mill_days_back days ago.
    if tg_table_name = 'mill_attendance' then
      if tg_op <> 'DELETE' then u_new := public.v2_worker_unit(new.worker_id); end if;
      if tg_op <> 'INSERT' then u_old := public.v2_worker_unit(old.worker_id); end if;
    else
      if tg_op <> 'DELETE' then u_new := new.unit_id; end if;
      if tg_op <> 'INSERT' then u_old := old.unit_id; end if;
    end if;
    if tg_op = 'INSERT' and not public.v2_mill_day_open(u_new, new.day) then
      raise exception '%', case when new.day > today then 'A day that has not come yet cannot be filled.'
                                when not public.v2_mill_window(new.day) then 'This day is too far back. Ask the owner to fill it.'
                                else 'This day is saved. Ask the owner to reopen it to correct it.' end using errcode = 'P0001';
    end if;
    if tg_op = 'UPDATE' and (new.day <> old.day or u_new is distinct from u_old) then
      raise exception 'The date or the mill of an entry cannot be changed. Remove it and add it on the right day.' using errcode = 'P0001';
    end if;
    if tg_table_name = 'mill_days' and tg_op = 'DELETE' then
      -- Reopening a saved day: the owner. Others: their own save of today, or their own holiday within the window.
      if not (old.created_by = auth.uid() and (old.day = today or (old.holiday and public.v2_mill_window(old.day)))) then
        raise exception 'Only the owner can reopen a saved day.' using errcode = 'P0001';
      end if;
    elsif tg_op in ('UPDATE', 'DELETE') and not public.v2_mill_day_open(u_old, old.day) then
      raise exception '%', case when not public.v2_mill_window(old.day) then 'This day is too far back. Ask the owner to correct it.'
                                else 'This day is saved. Ask the owner to reopen it to correct it.' end using errcode = 'P0001';
    end if;
  elsif not free then
    -- Vehicle trips and mill expenses: today only (4 Dec rule, unchanged).
    if tg_op = 'INSERT' and new.day <> today then
      raise exception 'You can only fill in today. Ask the owner to correct an earlier day.' using errcode = 'P0001';
    end if;
    if tg_op in ('UPDATE', 'DELETE') and (old.day <> today or (tg_op = 'UPDATE' and new.day <> old.day)) then
      raise exception 'Only today''s entries can be changed. Ask the owner to correct an earlier day.' using errcode = 'P0001';
    end if;
  end if;
  if tg_table_name = 'mill_expenses' and tg_op in ('INSERT', 'UPDATE') then
    if new.kind = 'fuel' and not public.is_owner() and (tg_op = 'INSERT' or old.kind <> 'fuel' or new.amount <> old.amount) then
      raise exception 'Vehicle fuel is entered by the owner.' using errcode = 'P0001';
    end if;
    if new.kind = 'monthly' and not (public.is_owner() or public.v2_office()) then
      raise exception 'Monthly expenses are entered by the owner or the accountant.' using errcode = 'P0001';
    end if;
  end if;
  if tg_op = 'INSERT' then
    new.created_at := now(); new.created_by := auth.uid(); new.updated_at := now(); new.updated_by := auth.uid();
  elsif tg_op = 'UPDATE' then
    new.created_at := old.created_at; new.created_by := old.created_by; new.updated_at := now(); new.updated_by := auth.uid();
  end if;
  if tg_table_name = 'mill_attendance' and tg_op in ('INSERT', 'UPDATE') then
    if tg_op = 'INSERT' then new.marked_at := now();
    elsif new.mark is distinct from old.mark then new.marked_at := now();
    else new.marked_at := old.marked_at; end if;
  end if;
  return coalesce(new, old);
end $$;

--
-- Name: v2_mill_stamp(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_mill_stamp() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO ''
    AS $$
begin
  if tg_table_name = 'vehicles' then new.vehicle_no := upper(regexp_replace(new.vehicle_no, '[^A-Za-z0-9]', '', 'g')); end if;
  if tg_op = 'UPDATE' then new.updated_at := now(); new.updated_by := coalesce(auth.uid(), new.updated_by); end if;
  return new;
end $$;

--
-- Name: v2_mill_window(date); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_mill_window(p_day date) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select p_day <= public.v2_today()
     and p_day >= public.v2_today() - greatest(0, least(31, public.v2_setting('mill_days_back')))::int;
$$;

--
-- Name: FUNCTION v2_mill_window(p_day date); Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON FUNCTION public.v2_mill_window(p_day date) IS 'True for today and for the days mill staff may still fill (owner setting mill_days_back).';

--
-- Name: v2_my_unit(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_my_unit() RETURNS bigint
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$ select pr.mill_unit_id from public.profiles pr where pr.id = (select auth.uid()) and pr.active; $$;

--
-- Name: v2_office(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_office() RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$ select public.has_perm('plan') or public.has_perm('finance') or public.has_perm('expenses'); $$;

--
-- Name: v2_post_note(bigint, text, boolean); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean DEFAULT false) RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare st text;
begin
  if not public.is_member() then raise exception 'not allowed'; end if;
  if coalesce(trim(p_message), '') = '' then raise exception 'Write the update first.'; end if;
  if p_admin_only and not public.has_perm('finance') then raise exception 'not allowed'; end if;
  select truck_stage into st from public.loads where id = p_load;
  if st is null then raise exception 'Load not found.'; end if;
  if st in ('planning','truck_fixed') and not public.has_perm('plan') then raise exception 'not allowed'; end if;
  insert into public.activity (load_id, entity, entity_id, action, changes, reason, truck_stage, visibility, actor)
  values (p_load, 'note', null, 'note', null, left(trim(p_message), 2000), st,
          case when p_admin_only then 'finance' else 'all' end, auth.uid());
  perform public.v2_touch(p_load);
end $$;

--
-- Name: v2_profile_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_profile_guard() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
begin
  if auth.uid() is null then return new; end if;   -- server-side (login service, which checks the caller itself)
  if not public.is_owner() and (new.role = 'owner' or old.role = 'owner' or new.perm_people is distinct from old.perm_people) then
    raise exception 'Only the owner can change owner accounts or the people permission.' using errcode = 'P0001';
  end if;
  return new;
end $$;

--
-- Name: v2_sees_profile(text, bigint); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_sees_profile(p_role text, p_unit bigint) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select public.is_member() and (public.is_owner() or public.v2_office()
         or case when (select pr.role from public.profiles pr where pr.id = (select auth.uid())) = 'mill'
                 then p_role = 'owner' or (p_unit is not null and p_unit = public.v2_my_unit())
                 else p_role <> 'mill' end);
$$;

--
-- Name: v2_setting(text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_setting(p_key text) RETURNS numeric
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
  select coalesce((select value from public.app_settings where key = p_key), 0);
$$;

--
-- Name: v2_stage_rules(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_stage_rules() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare n_lines int; n_open int; n_noslip int; moved boolean;
begin
  if new.truck_stage = 'going_to_load' then new.truck_stage := 'under_loading'; end if;   -- stage removed in app 3.5; older phones may still send it
  moved := (tg_op = 'INSERT' or new.truck_stage is distinct from old.truck_stage);
  if tg_op = 'UPDATE' and old.truck_stage in ('in_transit','delivered','completed') and not public.v2_office() then
    raise exception 'This truck has left. Only the owner or accountant can change it now.' using errcode = 'P0001';
  end if;
  if tg_op = 'UPDATE' and old.truck_stage = 'cancelled' and not public.has_perm('plan') then
    raise exception 'This load was cancelled by the owner. Only the owner can change it.' using errcode = 'P0001';
  end if;
  if moved and new.truck_stage in ('in_transit','delivered','completed') and not public.v2_office() then
    raise exception 'Staff stop at Loaded. The owner or accountant moves the truck after that.' using errcode = 'P0001';
  end if;
  if new.truck_stage in ('truck_fixed','under_loading','loaded','in_transit','delivered','completed')
     and coalesce(trim(new.vehicle_no), '') = '' then
    raise exception 'Enter the truck number before moving past Planning.' using errcode = 'P0001';
  end if;
  if moved and new.truck_stage in ('planning','truck_fixed','cancelled') and not public.has_perm('plan') then
    raise exception 'Only the owner can use Planning, Truck fixed or Cancel.' using errcode = 'P0001';
  end if;
  if moved and (new.truck_stage = 'completed' or (tg_op = 'UPDATE' and old.truck_stage = 'completed')) and not public.is_owner() then
    raise exception 'Only the owner can mark a load Completed or reopen it.' using errcode = 'P0001';
  end if;
  if moved and new.truck_stage = 'completed' and (tg_op = 'INSERT' or old.truck_stage <> 'delivered') then
    raise exception 'Mark the load Delivered before Completed.' using errcode = 'P0001';
  end if;
  if moved and new.truck_stage in ('loaded','in_transit','delivered','completed')
     and public.v2_setting('driver_photo_required') = 1 and not public.v2_has_driver_photo(new.id) then
    raise exception 'Driver photo with truck is mandatory.' using errcode = 'P0001';
  end if;
  if moved and new.truck_stage in ('loaded','in_transit','delivered','completed') then
    select count(*), count(*) filter (where line_status <> 'done') into n_lines, n_open from public.load_lines where load_id = new.id;
    if n_lines = 0 then raise exception 'Add at least one sawmill item before marking the load as Loaded.' using errcode = 'P0001'; end if;
    if n_open > 0 then raise exception 'Cannot mark as Loaded: % item(s) are not done yet.', n_open using errcode = 'P0001'; end if;
    if public.v2_setting('weigh_slip_required') = 1 then
      select count(*) into n_noslip from public.load_allocations a
       where a.load_id = new.id and not exists (select 1 from public.load_files f where f.allocation_id = a.id and f.kind = 'Weigh slip');
      if n_noslip > 0 then raise exception 'Cannot mark as Loaded: % sawmill(s) have no weigh slip yet.', n_noslip using errcode = 'P0001'; end if;
    end if;
  end if;
  return new;
end $$;

--
-- Name: v2_stamp(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_stamp() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO ''
    AS $$
begin
  new.updated_at := now();
  new.updated_by := auth.uid();
  return new;
end $$;

--
-- Name: v2_tally_clean(jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_tally_clean(p jsonb) RETURNS jsonb
    LANGUAGE plpgsql IMMUTABLE
    SET search_path TO ''
    AS $_$
declare t text; cells jsonb; k text; v jsonb; lw text[]; len numeric; w numeric; n numeric; o jsonb; res jsonb := '{}'::jsonb; tk text; ck text;
begin
  if p is null then return res; end if;
  if jsonb_typeof(p) <> 'object' then raise exception 'The tally is not in the right form.' using errcode = 'P0001'; end if;
  for t, cells in select key, value from jsonb_each(p) loop
    if t !~ '^[0-9]+(\.[0-9]+)?$' or t::numeric not in (1, 1.5, 2) then
      raise exception 'Thickness % inch is not on the tally (1, 1.5 or 2 inch).', t using errcode = 'P0001';
    end if;
    if jsonb_typeof(cells) <> 'object' then raise exception 'The tally is not in the right form.' using errcode = 'P0001'; end if;
    tk := trim_scale(t::numeric)::text;
    o := coalesce(res -> tk, '{}'::jsonb);
    for k, v in select key, value from jsonb_each(cells) loop
      lw := regexp_match(k, '^([0-9]+(?:\.[0-9]+)?)\|([0-9]+)$');
      if lw is null then raise exception 'Tally cell "%" is not a length|width.', k using errcode = 'P0001'; end if;
      len := lw[1]::numeric; w := lw[2]::numeric;
      if len < 1.5 or len > 11 or len * 4 <> trunc(len * 4) then
        raise exception 'Length % ft is not on the tally (1 ft 6 in to 11 ft, in 3-inch steps).', len using errcode = 'P0001';
      end if;
      if w < 3 or w > 18 then raise exception 'Width % inch is not on the tally (3 to 18 inches).', w using errcode = 'P0001'; end if;
      if jsonb_typeof(v) <> 'number' then raise exception 'Piece counts must be numbers.' using errcode = 'P0001'; end if;
      n := (v #>> '{}')::numeric;
      if n < 0 or n > 100000 or n <> trunc(n) then raise exception 'Piece counts must be whole numbers (0 to 100000).' using errcode = 'P0001'; end if;
      ck := trim_scale(len)::text || '|' || w::int::text;
      if n > 0 then o := o || jsonb_build_object(ck, n::int); else o := o - ck; end if;
    end loop;
    if o = '{}'::jsonb then res := res - tk; else res := res || jsonb_build_object(tk, o); end if;
  end loop;
  return res;
end $_$;

--
-- Name: v2_tally_items(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_tally_items() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare g text; pcs bigint; cf numeric; th text; lid bigint; dims text;
begin
  perform set_config('app.tally_write', '1', true);
  foreach g in array array['small','medium','large'] loop
    select coalesce(sum(x.pieces), 0), round(coalesce(sum(x.cft), 0), 3),
           string_agg(trim_scale(x.thickness)::text || '"', ', ' order by x.thickness)
      into pcs, cf, th
      from public.v2_tally_totals(new.counts) x where x.size_grade = g;
    dims := 'Piece tally, ' || coalesce(th, '') || ' thick';
    select id into lid from public.load_lines where tally_id = new.id and size_grade = g;
    if pcs > 0 then
      if lid is null then
        insert into public.load_lines (allocation_id, wood_type, unit, quantity, pieces, size_grade, dimensions, tally_id, change_reason)
        values (new.allocation_id, new.wood_type, 'CFT', cf, pcs, g, dims, new.id, new.change_reason);
      else
        update public.load_lines set wood_type = new.wood_type, quantity = cf, pieces = pcs, dimensions = dims, change_reason = new.change_reason
         where id = lid and (wood_type, quantity, pieces, dimensions) is distinct from (new.wood_type, cf, pcs::int, dims);
      end if;
    elsif lid is not null then
      delete from public.load_lines where id = lid;
    end if;
  end loop;
  perform set_config('app.tally_write', '', true);
  return null;
end $$;

--
-- Name: v2_tally_rules(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_tally_rules() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
declare a record; st text;
begin
  if tg_op <> 'DELETE' then
    if tg_op = 'UPDATE' and new.allocation_id <> old.allocation_id then
      raise exception 'A tally cannot move to another sawmill.' using errcode = 'P0001';
    end if;
    select load_id, sawmill_id into a from public.load_allocations where id = new.allocation_id;
    if not found then raise exception 'Sawmill allocation not found.' using errcode = 'P0001'; end if;
    new.load_id := a.load_id; new.sawmill_id := a.sawmill_id;
    new.wood_type := trim(new.wood_type);
    new.counts := public.v2_tally_clean(new.counts);
  end if;
  select truck_stage into st from public.loads where id = coalesce(new.load_id, old.load_id);
  if st in ('loaded','in_transit','delivered','completed') then
    raise exception 'This load is already %. Move it back to Under loading first to change its tally.', replace(st, '_', ' ')
      using errcode = 'P0001';
  end if;
  return coalesce(new, old);
end $$;

--
-- Name: v2_tally_totals(jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_tally_totals(p jsonb) RETURNS TABLE(thickness numeric, size_grade text, pieces bigint, cft numeric)
    LANGUAGE sql STABLE
    SET search_path TO ''
    AS $$
  select t.key::numeric,
         public.size_grade_for(split_part(c.key, '|', 1)::numeric),
         sum((c.value #>> '{}')::bigint),
         sum(t.key::numeric * split_part(c.key, '|', 2)::numeric * split_part(c.key, '|', 1)::numeric * (c.value #>> '{}')::numeric / 144)
    from jsonb_each(coalesce(p, '{}'::jsonb)) t, jsonb_each(t.value) c
   group by 1, 2
$$;

--
-- Name: v2_target_stamp(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_target_stamp() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO ''
    AS $$ begin new.updated_at := now(); new.updated_by := coalesce(auth.uid(), new.updated_by); return new; end $$;

--
-- Name: v2_today(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_today() RETURNS date
    LANGUAGE sql STABLE
    SET search_path TO ''
    AS $$ select (now() at time zone 'Asia/Kolkata')::date; $$;

--
-- Name: v2_touch(bigint); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_touch(p_load bigint) RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
begin
  if auth.uid() is null or p_load is null then return; end if;
  if not exists (select 1 from public.loads where id = p_load) then return; end if;
  insert into public.load_reviews (load_id, user_id, reviewed_at) values (p_load, auth.uid(), now())
  on conflict (load_id, user_id) do update set reviewed_at = excluded.reviewed_at;
end $$;

--
-- Name: v2_worker_unit(bigint); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.v2_worker_unit(p_worker bigint) RETURNS bigint
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$ select w.unit_id from public.mill_workers w where w.id = p_worker; $$;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: activity; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.activity (
    id bigint NOT NULL,
    load_id bigint,
    entity text NOT NULL,
    entity_id text,
    action text NOT NULL,
    changes jsonb,
    reason text,
    truck_stage text,
    visibility text DEFAULT 'all'::text NOT NULL,
    actor uuid,
    at timestamp with time zone DEFAULT now() NOT NULL,
    major boolean GENERATED ALWAYS AS (public.v2_is_major(entity, action, changes)) STORED,
    CONSTRAINT activity_action_check CHECK ((action = ANY (ARRAY['insert'::text, 'update'::text, 'delete'::text, 'stage'::text, 'note'::text]))),
    CONSTRAINT activity_visibility_check CHECK ((visibility = ANY (ARRAY['all'::text, 'finance'::text, 'expenses'::text])))
);

--
-- Name: activity_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.activity ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.activity_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: app_settings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.app_settings (
    key text NOT NULL,
    value numeric NOT NULL,
    label text
);

--
-- Name: attendance; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.attendance (
    id bigint NOT NULL,
    person_id uuid NOT NULL,
    day date NOT NULL,
    mark text NOT NULL,
    overtime boolean DEFAULT false NOT NULL,
    note text,
    day_note text,
    marked_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT attendance_day_note_check CHECK (((day_note IS NULL) OR (length(day_note) <= 2000))),
    CONSTRAINT attendance_mark_check CHECK ((mark = ANY (ARRAY['present'::text, 'half'::text, 'absent'::text]))),
    CONSTRAINT attendance_note_check CHECK (((note IS NULL) OR (length(note) <= 500)))
);

--
-- Name: TABLE attendance; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.attendance IS 'One mark per person per day: present, half day or absent (owner can add overtime). day_note is the person''s day-end note.';

--
-- Name: attendance_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.attendance_history (
    id bigint NOT NULL,
    entity text NOT NULL,
    entity_id bigint,
    person_id uuid,
    day date,
    action text NOT NULL,
    old_row jsonb,
    new_row jsonb,
    at timestamp with time zone DEFAULT now() NOT NULL,
    actor uuid DEFAULT auth.uid()
);

--
-- Name: TABLE attendance_history; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.attendance_history IS 'Every change or removal of attendance and daily updates: who, when, old and new values. Owner only; written by trigger.';

--
-- Name: attendance_history_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.attendance_history ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.attendance_history_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: attendance_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.attendance ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.attendance_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: day_visits; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.day_visits (
    id bigint NOT NULL,
    person_id uuid NOT NULL,
    day date NOT NULL,
    sawmill_id bigint,
    place text NOT NULL,
    work text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT day_visits_place_check CHECK (((length(TRIM(BOTH FROM place)) >= 1) AND (length(TRIM(BOTH FROM place)) <= 120))),
    CONSTRAINT day_visits_work_check CHECK (((length(TRIM(BOTH FROM work)) >= 1) AND (length(TRIM(BOTH FROM work)) <= 1000)))
);

--
-- Name: TABLE day_visits; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.day_visits IS 'Daily updates: where a person went (a saved mill or any place) and what they did.';

--
-- Name: day_visits_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.day_visits ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.day_visits_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: expense_categories; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.expense_categories (
    name text NOT NULL,
    sort integer DEFAULT 100 NOT NULL,
    active boolean DEFAULT true NOT NULL,
    CONSTRAINT expense_categories_name_check CHECK ((length(TRIM(BOTH FROM name)) > 0))
);

--
-- Name: holidays; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.holidays (
    day date NOT NULL,
    name text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    CONSTRAINT holidays_name_check CHECK (((length(TRIM(BOTH FROM name)) >= 1) AND (length(TRIM(BOTH FROM name)) <= 80)))
);

--
-- Name: TABLE holidays; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.holidays IS 'Festival or closed days, marked by the owner; not counted as absences.';

--
-- Name: line_prices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.line_prices (
    line_id bigint NOT NULL,
    rate numeric(12,2),
    adjustment numeric(12,2) DEFAULT 0 NOT NULL,
    change_reason text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    gst_mode text DEFAULT 'none'::text NOT NULL,
    gst_rate numeric(5,2),
    CONSTRAINT line_prices_gst_mode_check CHECK ((gst_mode = ANY (ARRAY['none'::text, 'cgst_sgst'::text, 'igst'::text]))),
    CONSTRAINT line_prices_gst_rate_check CHECK (((gst_rate IS NULL) OR ((gst_rate >= (0)::numeric) AND (gst_rate <= (100)::numeric)))),
    CONSTRAINT line_prices_gst_rate_needed CHECK (((gst_mode = 'none'::text) OR (gst_rate IS NOT NULL))),
    CONSTRAINT line_prices_rate_check CHECK ((rate >= (0)::numeric))
);

--
-- Name: load_allocations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.load_allocations (
    id bigint NOT NULL,
    load_id bigint NOT NULL,
    sawmill_id bigint NOT NULL,
    owner_name text,
    party_name text,
    notes text,
    change_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    reached_at timestamp with time zone,
    loading_done_at timestamp with time zone,
    slip_net_weight_t numeric(7,3),
    CONSTRAINT load_allocations_slip_net_weight_t_check CHECK (((slip_net_weight_t > (0)::numeric) AND (slip_net_weight_t < (100)::numeric)))
);

--
-- Name: load_allocations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.load_allocations ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.load_allocations_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: load_billing; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.load_billing (
    load_id bigint NOT NULL,
    invoice_no text,
    invoice_date date,
    sale_unit text,
    sale_qty numeric(12,3),
    sale_rate numeric(12,2),
    sale_adjustment numeric(12,2) DEFAULT 0 NOT NULL,
    gst_amount numeric(12,2) DEFAULT 0 NOT NULL,
    credit_days integer,
    change_reason text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    gst_mode text,
    gst_rate numeric(5,2),
    CONSTRAINT load_billing_credit_days_check CHECK (((credit_days >= 0) AND (credit_days <= 365))),
    CONSTRAINT load_billing_gst_amount_check CHECK ((gst_amount >= (0)::numeric)),
    CONSTRAINT load_billing_gst_mode_check CHECK (((gst_mode IS NULL) OR (gst_mode = ANY (ARRAY['none'::text, 'cgst_sgst'::text, 'igst'::text])))),
    CONSTRAINT load_billing_gst_rate_check CHECK (((gst_rate IS NULL) OR ((gst_rate >= (0)::numeric) AND (gst_rate <= (100)::numeric)))),
    CONSTRAINT load_billing_gst_rate_needed CHECK (((gst_mode IS NULL) OR (gst_mode = 'none'::text) OR (gst_rate IS NOT NULL))),
    CONSTRAINT load_billing_sale_qty_check CHECK ((sale_qty >= (0)::numeric)),
    CONSTRAINT load_billing_sale_rate_check CHECK ((sale_rate >= (0)::numeric)),
    CONSTRAINT load_billing_sale_unit_check CHECK ((sale_unit = ANY (ARRAY['CFT'::text, 'CBM'::text, 'RFT'::text, 'SFT'::text, 'Tons'::text, 'Pieces'::text, 'Quintal'::text, 'Kg'::text])))
);

--
-- Name: COLUMN load_billing.gst_mode; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.load_billing.gst_mode IS 'none = without GST; cgst_sgst or igst = with GST at gst_rate %. Empty = older bills with a typed GST amount.';

--
-- Name: load_costs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.load_costs (
    id bigint NOT NULL,
    load_id bigint NOT NULL,
    cost_type text NOT NULL,
    amount numeric(12,2) NOT NULL,
    paid_to text,
    paid_on date,
    note text,
    change_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    allocation_id bigint,
    receipt_path text,
    CONSTRAINT load_costs_amount_check CHECK ((amount >= (0)::numeric)),
    CONSTRAINT load_costs_cost_type_check CHECK ((length(TRIM(BOTH FROM cost_type)) > 0))
);

--
-- Name: load_costs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.load_costs ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.load_costs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: load_files; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.load_files (
    id bigint NOT NULL,
    load_id bigint NOT NULL,
    kind text DEFAULT 'Other'::text NOT NULL,
    storage_path text NOT NULL,
    file_name text,
    mime_type text,
    size_bytes integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    allocation_id bigint,
    CONSTRAINT load_files_kind_check CHECK ((length(TRIM(BOTH FROM kind)) > 0))
);

--
-- Name: load_files_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.load_files ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.load_files_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: load_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.load_lines (
    id bigint NOT NULL,
    load_id bigint NOT NULL,
    sawmill_id bigint NOT NULL,
    wood_type text NOT NULL,
    unit text NOT NULL,
    quantity numeric(12,3),
    length_ft numeric(6,2),
    size_grade text,
    line_status text DEFAULT 'planned'::text NOT NULL,
    loaded_on date,
    notes text,
    change_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    allocation_id bigint NOT NULL,
    dimensions text,
    pieces integer,
    tally_id bigint,
    details jsonb,
    CONSTRAINT load_lines_details_check CHECK (((details IS NULL) OR ((jsonb_typeof(details) = 'array'::text) AND ((jsonb_array_length(details) >= 1) AND (jsonb_array_length(details) <= 50)) AND (NOT jsonb_path_exists(details, '$[*]?((!(exists (@."d")) || @."d".type() != "string") || @."d" == "")'::jsonpath)) AND (NOT jsonb_path_exists(details, '$[*]?((exists (@."pcs") && @."pcs" != null) && ((@."pcs".type() != "number" || @."pcs" < 0) || @."pcs" != @."pcs".floor()))'::jsonpath))))),
    CONSTRAINT load_lines_length_ft_check CHECK ((length_ft > (0)::numeric)),
    CONSTRAINT load_lines_line_status_check CHECK ((line_status = ANY (ARRAY['planned'::text, 'loading'::text, 'done'::text]))),
    CONSTRAINT load_lines_pieces_check CHECK ((pieces >= 0)),
    CONSTRAINT load_lines_quantity_check CHECK ((quantity >= (0)::numeric)),
    CONSTRAINT load_lines_size_grade_check CHECK ((size_grade = ANY (ARRAY['small'::text, 'medium'::text, 'large'::text, 'mixed'::text]))),
    CONSTRAINT load_lines_unit_check CHECK ((unit = ANY (ARRAY['CFT'::text, 'CBM'::text, 'RFT'::text, 'SFT'::text, 'Tons'::text, 'Pieces'::text, 'Quintal'::text, 'Kg'::text]))),
    CONSTRAINT load_lines_wood_type_check CHECK ((length(TRIM(BOTH FROM wood_type)) > 0))
);

--
-- Name: load_lines_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.load_lines ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.load_lines_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: load_no_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.load_no_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

--
-- Name: load_reviews; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.load_reviews (
    load_id bigint NOT NULL,
    user_id uuid DEFAULT auth.uid() NOT NULL,
    reviewed_at timestamp with time zone DEFAULT now() NOT NULL
);

--
-- Name: load_tallies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.load_tallies (
    id bigint NOT NULL,
    load_id bigint NOT NULL,
    allocation_id bigint NOT NULL,
    sawmill_id bigint NOT NULL,
    wood_type text NOT NULL,
    counts jsonb DEFAULT '{}'::jsonb NOT NULL,
    notes text,
    change_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    CONSTRAINT load_tallies_wood_type_check CHECK ((length(TRIM(BOTH FROM wood_type)) > 0))
);

--
-- Name: load_tallies_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.load_tallies ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.load_tallies_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: loads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.loads (
    id bigint NOT NULL,
    load_no text DEFAULT ('L-'::text || lpad((nextval('public.load_no_seq'::regclass))::text, 4, '0'::text)) NOT NULL,
    load_date date DEFAULT ((now() AT TIME ZONE 'Asia/Kolkata'::text))::date NOT NULL,
    truck_stage text DEFAULT 'planning'::text NOT NULL,
    vehicle_no text,
    capacity_t numeric(5,1),
    driver_name text,
    driver_phone text,
    transporter_id bigint,
    party_id bigint,
    destination text,
    destination_state text,
    eway_bill_no text,
    notes text,
    change_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    net_weight_t numeric(7,3),
    capacity_cft numeric(8,1),
    CONSTRAINT loads_capacity_cft_check CHECK ((capacity_cft > (0)::numeric)),
    CONSTRAINT loads_capacity_t_check CHECK ((capacity_t > (0)::numeric)),
    CONSTRAINT loads_net_weight_t_check CHECK (((net_weight_t > (0)::numeric) AND (net_weight_t < (100)::numeric))),
    CONSTRAINT loads_truck_stage_check CHECK ((truck_stage = ANY (ARRAY['planning'::text, 'truck_fixed'::text, 'under_loading'::text, 'loaded'::text, 'in_transit'::text, 'delivered'::text, 'completed'::text, 'cancelled'::text])))
);

--
-- Name: loads_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.loads ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.loads_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_attendance; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_attendance (
    id bigint NOT NULL,
    worker_id bigint NOT NULL,
    day date NOT NULL,
    mark text NOT NULL,
    overtime boolean DEFAULT false NOT NULL,
    note text,
    marked_at timestamp with time zone DEFAULT now() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT mill_attendance_mark_check CHECK ((mark = ANY (ARRAY['present'::text, 'half'::text, 'absent'::text]))),
    CONSTRAINT mill_attendance_note_check CHECK (((note IS NULL) OR (length(note) <= 500)))
);

--
-- Name: TABLE mill_attendance; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_attendance IS 'The supervisor''s attendance sheet: one mark per worker per day (overtime as a tick).';

--
-- Name: mill_attendance_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_attendance ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_attendance_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_cash; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_cash (
    id bigint NOT NULL,
    unit_id bigint NOT NULL,
    day date NOT NULL,
    direction text NOT NULL,
    amount numeric(12,2) NOT NULL,
    category text NOT NULL,
    supplier_id bigint,
    by_owner boolean DEFAULT false NOT NULL,
    description text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    item text,
    qty numeric(12,3),
    qty_unit text,
    CONSTRAINT mill_cash_amount_check CHECK ((amount > (0)::numeric)),
    CONSTRAINT mill_cash_category_check CHECK (((length(TRIM(BOTH FROM category)) >= 1) AND (length(TRIM(BOTH FROM category)) <= 40))),
    CONSTRAINT mill_cash_check CHECK (((by_owner = false) OR ((direction = 'out'::text) AND (supplier_id IS NOT NULL)))),
    CONSTRAINT mill_cash_description_check CHECK (((description IS NULL) OR (length(description) <= 300))),
    CONSTRAINT mill_cash_direction_check CHECK ((direction = ANY (ARRAY['in'::text, 'out'::text]))),
    CONSTRAINT mill_cash_item_check CHECK (((item IS NULL) OR (length(item) <= 60))),
    CONSTRAINT mill_cash_qty_check CHECK (((qty IS NULL) OR (qty > (0)::numeric))),
    CONSTRAINT mill_cash_qty_unit_check CHECK (((qty_unit IS NULL) OR (length(qty_unit) <= 12)))
);

--
-- Name: TABLE mill_cash; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_cash IS 'The mill cash book: money in (from the owner, other) and out (expenses, advances, wages). by_owner: an advance the owner paid directly, outside the mill cash.';

--
-- Name: COLUMN mill_cash.item; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.mill_cash.item IS 'For an expense: what was bought (Rope, Diesel, Engine oil…), as on the paper''s Expenditure list.';

--
-- Name: mill_cash_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_cash ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_cash_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_days; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_days (
    id bigint NOT NULL,
    unit_id bigint NOT NULL,
    day date NOT NULL,
    holiday boolean DEFAULT false NOT NULL,
    att_none boolean DEFAULT false NOT NULL,
    prod_none boolean DEFAULT false NOT NULL,
    in_none boolean DEFAULT false NOT NULL,
    out_none boolean DEFAULT false NOT NULL,
    cash_none boolean DEFAULT false NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT mill_days_note_check CHECK (((note IS NULL) OR (length(note) <= 1000)))
);

--
-- Name: TABLE mill_days; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_days IS 'A closed day of one mill''s book. It can be saved only when every part is filled or marked "No data", or the day is a holiday. note: what the supervisor did and where he went.';

--
-- Name: mill_days_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_days ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_days_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_expenses; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_expenses (
    id bigint NOT NULL,
    day date NOT NULL,
    kind text DEFAULT 'mill'::text NOT NULL,
    unit_id bigint,
    vehicle_id bigint,
    item text NOT NULL,
    qty numeric(12,3),
    qty_unit text,
    amount numeric(12,2) NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT mill_expenses_amount_check CHECK ((amount > (0)::numeric)),
    CONSTRAINT mill_expenses_check CHECK (((kind = ANY (ARRAY['driver'::text, 'fuel'::text, 'repair'::text, 'vehicle'::text])) = (vehicle_id IS NOT NULL))),
    CONSTRAINT mill_expenses_item_check CHECK (((length(TRIM(BOTH FROM item)) >= 1) AND (length(TRIM(BOTH FROM item)) <= 120))),
    CONSTRAINT mill_expenses_kind_check CHECK ((kind = ANY (ARRAY['mill'::text, 'monthly'::text, 'driver'::text, 'fuel'::text, 'repair'::text, 'vehicle'::text]))),
    CONSTRAINT mill_expenses_note_check CHECK (((note IS NULL) OR (length(note) <= 500))),
    CONSTRAINT mill_expenses_qty_check CHECK (((qty IS NULL) OR (qty > (0)::numeric))),
    CONSTRAINT mill_expenses_qty_unit_check CHECK (((qty_unit IS NULL) OR (length(qty_unit) <= 20)))
);

--
-- Name: TABLE mill_expenses; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_expenses IS 'Mill side money out: mill expenses, monthly expenses, and vehicle money (driver, fuel, repair, other).';

--
-- Name: mill_expenses_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_expenses ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_expenses_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_history (
    id bigint NOT NULL,
    entity text NOT NULL,
    entity_id bigint,
    day date,
    action text NOT NULL,
    old_row jsonb,
    new_row jsonb,
    at timestamp with time zone DEFAULT now() NOT NULL,
    actor uuid DEFAULT auth.uid()
);

--
-- Name: TABLE mill_history; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_history IS 'Every change or removal of mill attendance, trips and expenses: who, when, old and new values. Owner only; written by trigger.';

--
-- Name: mill_history_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_history ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_history_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_incoming; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_incoming (
    id bigint NOT NULL,
    unit_id bigint NOT NULL,
    day date NOT NULL,
    vehicle_no text,
    supplier_id bigint,
    from_name text,
    wood text NOT NULL,
    qty numeric(12,3) NOT NULL,
    qty_unit text DEFAULT 'Kg'::text NOT NULL,
    rate numeric(12,2),
    amount numeric(14,2) GENERATED ALWAYS AS (round((qty * rate), 2)) STORED,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    permit_no text,
    CONSTRAINT mill_incoming_check CHECK (((supplier_id IS NOT NULL) OR (from_name IS NOT NULL))),
    CONSTRAINT mill_incoming_from_name_check CHECK (((from_name IS NULL) OR (length(from_name) <= 80))),
    CONSTRAINT mill_incoming_note_check CHECK (((note IS NULL) OR (length(note) <= 500))),
    CONSTRAINT mill_incoming_permit_no_check CHECK (((permit_no IS NULL) OR (length(permit_no) <= 40))),
    CONSTRAINT mill_incoming_qty_check CHECK ((qty > (0)::numeric)),
    CONSTRAINT mill_incoming_qty_unit_check CHECK ((qty_unit = ANY (ARRAY['Kg'::text, 'Tons'::text, 'CFT'::text, 'Pieces'::text, 'RFT'::text, 'SFT'::text, 'CBM'::text]))),
    CONSTRAINT mill_incoming_rate_check CHECK (((rate IS NULL) OR (rate >= (0)::numeric))),
    CONSTRAINT mill_incoming_vehicle_no_check CHECK (((vehicle_no IS NULL) OR (length(vehicle_no) <= 20))),
    CONSTRAINT mill_incoming_wood_check CHECK (((length(TRIM(BOTH FROM wood)) >= 1) AND (length(TRIM(BOTH FROM wood)) <= 80)))
);

--
-- Name: TABLE mill_incoming; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_incoming IS 'Wood brought into the mill: from whom, what, how much; rate (owner or mill staff) gives the amount.';

--
-- Name: COLUMN mill_incoming.permit_no; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.mill_incoming.permit_no IS 'Transit permit or bill number that came with the wood (optional; exempted woods may have none).';

--
-- Name: mill_incoming_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_incoming ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_incoming_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_labour; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_labour (
    id bigint NOT NULL,
    unit_id bigint NOT NULL,
    day date NOT NULL,
    men integer NOT NULL,
    work text,
    amount numeric(12,2),
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    women integer DEFAULT 0 NOT NULL,
    rate_men numeric(10,2),
    rate_women numeric(10,2),
    CONSTRAINT mill_labour_amount_check CHECK (((amount IS NULL) OR (amount >= (0)::numeric))),
    CONSTRAINT mill_labour_men_check CHECK (((men >= 0) AND (men <= 500))),
    CONSTRAINT mill_labour_note_check CHECK (((note IS NULL) OR (length(note) <= 300))),
    CONSTRAINT mill_labour_rate_amount CHECK ((((rate_men IS NULL) AND (rate_women IS NULL)) OR ((amount IS NOT NULL) AND (amount = round((((men)::numeric * COALESCE(rate_men, (0)::numeric)) + ((women)::numeric * COALESCE(rate_women, (0)::numeric))), 2))))),
    CONSTRAINT mill_labour_rate_men_check CHECK (((rate_men IS NULL) OR (rate_men >= (0)::numeric))),
    CONSTRAINT mill_labour_rate_women_check CHECK (((rate_women IS NULL) OR (rate_women >= (0)::numeric))),
    CONSTRAINT mill_labour_someone CHECK (((men + women) >= 1)),
    CONSTRAINT mill_labour_women_check CHECK (((women >= 0) AND (women <= 500))),
    CONSTRAINT mill_labour_work_check CHECK (((work IS NULL) OR (length(work) <= 120)))
);

--
-- Name: TABLE mill_labour; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_labour IS 'Outside labourers called for a day: how many, for what, how much they were paid.';

--
-- Name: COLUMN mill_labour.rate_men; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.mill_labour.rate_men IS 'Rate for one man for the day. With rates, amount = men × rate_men + women × rate_women (the paper''s NMR).';

--
-- Name: mill_labour_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_labour ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_labour_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_outgoing; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_outgoing (
    id bigint NOT NULL,
    unit_id bigint NOT NULL,
    day date NOT NULL,
    vehicle_no text,
    buyer text,
    item text NOT NULL,
    qty numeric(14,4) NOT NULL,
    qty_unit text DEFAULT 'Tons'::text NOT NULL,
    amount_received numeric(12,2) DEFAULT 0 NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    permit_no text,
    rate numeric(12,2),
    sale_value numeric(14,2) GENERATED ALWAYS AS (round((qty * rate), 2)) STORED,
    CONSTRAINT mill_outgoing_amount_received_check CHECK ((amount_received >= (0)::numeric)),
    CONSTRAINT mill_outgoing_buyer_check CHECK (((buyer IS NULL) OR (length(buyer) <= 80))),
    CONSTRAINT mill_outgoing_item_check CHECK (((length(TRIM(BOTH FROM item)) >= 1) AND (length(TRIM(BOTH FROM item)) <= 120))),
    CONSTRAINT mill_outgoing_note_check CHECK (((note IS NULL) OR (length(note) <= 500))),
    CONSTRAINT mill_outgoing_permit_no_check CHECK (((permit_no IS NULL) OR (length(permit_no) <= 40))),
    CONSTRAINT mill_outgoing_qty_check CHECK ((qty > (0)::numeric)),
    CONSTRAINT mill_outgoing_qty_unit_check CHECK ((qty_unit = ANY (ARRAY['Tons'::text, 'Kg'::text, 'CFT'::text, 'Pieces'::text, 'RFT'::text, 'SFT'::text, 'CBM'::text]))),
    CONSTRAINT mill_outgoing_rate_check CHECK (((rate IS NULL) OR (rate >= (0)::numeric))),
    CONSTRAINT mill_outgoing_vehicle_no_check CHECK (((vehicle_no IS NULL) OR (length(vehicle_no) <= 20)))
);

--
-- Name: TABLE mill_outgoing; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_outgoing IS 'What left the mill (firewood, planks, small village sales) and the money received for it (it goes into the cash book).';

--
-- Name: COLUMN mill_outgoing.permit_no; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.mill_outgoing.permit_no IS 'Permit or bill number given with the load (optional).';

--
-- Name: COLUMN mill_outgoing.rate; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.mill_outgoing.rate IS 'Sale rate per unit (optional; the owner or the mill sets it). sale_value = qty × rate.';

--
-- Name: mill_outgoing_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_outgoing ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_outgoing_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_production; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_production (
    id bigint NOT NULL,
    unit_id bigint NOT NULL,
    day date NOT NULL,
    item text NOT NULL,
    qty numeric(14,4),
    qty_unit text DEFAULT 'CFT'::text NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    size text,
    lengths jsonb,
    CONSTRAINT mill_production_item_check CHECK (((length(TRIM(BOTH FROM item)) >= 1) AND (length(TRIM(BOTH FROM item)) <= 120))),
    CONSTRAINT mill_production_lengths_check CHECK (((lengths IS NULL) OR ((jsonb_typeof(lengths) = 'array'::text) AND (jsonb_array_length(lengths) <= 50)))),
    CONSTRAINT mill_production_note_check CHECK (((note IS NULL) OR (length(note) <= 500))),
    CONSTRAINT mill_production_qty_check CHECK (((qty IS NULL) OR (qty > (0)::numeric))),
    CONSTRAINT mill_production_qty_unit_check CHECK ((qty_unit = ANY (ARRAY['CFT'::text, 'Pieces'::text, 'Tons'::text, 'Kg'::text, 'RFT'::text, 'SFT'::text, 'CBM'::text]))),
    CONSTRAINT mill_production_size_check CHECK (((size IS NULL) OR (length(size) <= 40)))
);

--
-- Name: TABLE mill_production; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_production IS 'What the mill cut that day (e.g. planks 3×2) and how much. Quantities are typed; no formula is assumed.';

--
-- Name: COLUMN mill_production.qty; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.mill_production.qty IS 'As counted by the mill (e.g. CFT). Empty until it is measured. Never calculated by the app.';

--
-- Name: COLUMN mill_production.size; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.mill_production.size IS 'Size as the mill writes it, e.g. 2×2 or 3×2.';

--
-- Name: COLUMN mill_production.lengths; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.mill_production.lengths IS 'Length lines as on the paper: [{"d": "6 ft", "pcs": 70}, …].';

--
-- Name: mill_production_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_production ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_production_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_stock; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_stock (
    id bigint NOT NULL,
    unit_id bigint NOT NULL,
    day date NOT NULL,
    value numeric(14,2) NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT mill_stock_note_check CHECK (((note IS NULL) OR (length(note) <= 300))),
    CONSTRAINT mill_stock_value_check CHECK ((value >= (0)::numeric))
);

--
-- Name: TABLE mill_stock; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_stock IS 'Value of wood and sawn sizes in a mill''s yard at the end of a day, as the owner counts it. Used only for profit after stock.';

--
-- Name: mill_stock_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_stock ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_stock_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_suppliers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_suppliers (
    id bigint NOT NULL,
    unit_id bigint NOT NULL,
    name text NOT NULL,
    phone text,
    place text,
    notes text,
    active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT mill_suppliers_name_check CHECK (((length(TRIM(BOTH FROM name)) >= 1) AND (length(TRIM(BOTH FROM name)) <= 80))),
    CONSTRAINT mill_suppliers_notes_check CHECK (((notes IS NULL) OR (length(notes) <= 500))),
    CONSTRAINT mill_suppliers_phone_check CHECK (((phone IS NULL) OR (length(phone) <= 20))),
    CONSTRAINT mill_suppliers_place_check CHECK (((place IS NULL) OR (length(place) <= 120)))
);

--
-- Name: TABLE mill_suppliers; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_suppliers IS 'People who bring wood to one of our mills. Their ledger: advances given and wood received.';

--
-- Name: mill_suppliers_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_suppliers ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_suppliers_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_units; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_units (
    id bigint NOT NULL,
    name text NOT NULL,
    place text,
    active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    CONSTRAINT mill_units_name_check CHECK (((length(TRIM(BOTH FROM name)) >= 1) AND (length(TRIM(BOTH FROM name)) <= 80))),
    CONSTRAINT mill_units_place_check CHECK (((place IS NULL) OR (length(place) <= 120)))
);

--
-- Name: TABLE mill_units; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_units IS 'Our own saw mills (the Mill side of the app). Added by the owner.';

--
-- Name: mill_units_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_units ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_units_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: mill_workers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mill_workers (
    id bigint NOT NULL,
    unit_id bigint NOT NULL,
    name text NOT NULL,
    work text,
    active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    daily_wage numeric(10,2),
    ot_amount numeric(10,2),
    grp text,
    CONSTRAINT mill_workers_daily_wage_check CHECK (((daily_wage IS NULL) OR (daily_wage >= (0)::numeric))),
    CONSTRAINT mill_workers_grp_check CHECK (((grp IS NULL) OR (length(grp) <= 30))),
    CONSTRAINT mill_workers_name_check CHECK (((length(TRIM(BOTH FROM name)) >= 1) AND (length(TRIM(BOTH FROM name)) <= 80))),
    CONSTRAINT mill_workers_ot_amount_check CHECK (((ot_amount IS NULL) OR (ot_amount >= (0)::numeric))),
    CONSTRAINT mill_workers_work_check CHECK (((work IS NULL) OR (length(work) <= 120)))
);

--
-- Name: TABLE mill_workers; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.mill_workers IS 'Workers at our own mills, marked on the supervisor''s attendance sheet (they have no login).';

--
-- Name: COLUMN mill_workers.grp; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.mill_workers.grp IS 'Optional group on the weekly pay sheet; the paper shows a subtotal per group.';

--
-- Name: mill_workers_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mill_workers ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mill_workers_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: parties; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.parties (
    id bigint NOT NULL,
    name text NOT NULL,
    city text,
    phone text,
    notes text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    kind text DEFAULT 'buyer'::text NOT NULL,
    state text,
    credit_days integer DEFAULT 30 NOT NULL,
    gstin text,
    CONSTRAINT parties_credit_days_check CHECK (((credit_days >= 0) AND (credit_days <= 365))),
    CONSTRAINT parties_kind_check CHECK ((kind = ANY (ARRAY['buyer'::text, 'transporter'::text]))),
    CONSTRAINT parties_name_check CHECK ((length(TRIM(BOTH FROM name)) > 0))
);

--
-- Name: parties_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.parties ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.parties_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: password_resets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.password_resets (
    id bigint NOT NULL,
    profile_id uuid NOT NULL,
    requested_at timestamp with time zone DEFAULT now() NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    code_hash text,
    approved_by uuid,
    approved_at timestamp with time zone,
    expires_at timestamp with time zone,
    attempts integer DEFAULT 0 NOT NULL,
    done_at timestamp with time zone,
    CONSTRAINT password_resets_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'used'::text, 'cancelled'::text])))
);

--
-- Name: TABLE password_resets; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.password_resets IS 'Forgot-password requests. An owner approves one and gets a 6-digit code (only its hash is kept).';

--
-- Name: password_resets_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.password_resets ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.password_resets_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: payments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments (
    id bigint NOT NULL,
    load_id bigint,
    party_kind text NOT NULL,
    party_id bigint,
    sawmill_id bigint,
    amount numeric(14,2) NOT NULL,
    paid_on date DEFAULT ((now() AT TIME ZONE 'Asia/Kolkata'::text))::date NOT NULL,
    mode text DEFAULT 'bank'::text NOT NULL,
    reference text,
    note text,
    change_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    paid_by text DEFAULT 'us'::text NOT NULL,
    CONSTRAINT payments_amount_check CHECK ((amount > (0)::numeric)),
    CONSTRAINT payments_check CHECK ((((party_kind = 'mill'::text) AND (sawmill_id IS NOT NULL) AND (party_id IS NULL)) OR ((party_kind = ANY (ARRAY['buyer'::text, 'transporter'::text])) AND (party_id IS NOT NULL) AND (sawmill_id IS NULL)))),
    CONSTRAINT payments_mode_check CHECK ((mode = ANY (ARRAY['cash'::text, 'upi'::text, 'bank'::text, 'cheque'::text, 'other'::text]))),
    CONSTRAINT payments_paid_by_check CHECK ((paid_by = ANY (ARRAY['us'::text, 'party'::text]))),
    CONSTRAINT payments_paid_by_transporter CHECK (((paid_by = 'us'::text) OR (party_kind = 'transporter'::text))),
    CONSTRAINT payments_party_kind_check CHECK ((party_kind = ANY (ARRAY['buyer'::text, 'mill'::text, 'transporter'::text])))
);

--
-- Name: COLUMN payments.paid_by; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.payments.paid_by IS 'Payments to the transporter: us = Aditya Traders paid; party = the buyer paid the transporter. The buyer''s balance is not changed (accountant to decide).';

--
-- Name: payments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.payments ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.payments_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.profiles (
    id uuid NOT NULL,
    email text,
    full_name text DEFAULT ''::text NOT NULL,
    role text DEFAULT 'staff'::text NOT NULL,
    active boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    phone text,
    perm_plan boolean DEFAULT false NOT NULL,
    perm_finance boolean DEFAULT false NOT NULL,
    perm_expenses boolean DEFAULT false NOT NULL,
    perm_people boolean DEFAULT false NOT NULL,
    perm_rates boolean DEFAULT false NOT NULL,
    perm_mill boolean DEFAULT false NOT NULL,
    perm_mill_att boolean DEFAULT false NOT NULL,
    mill_unit_id bigint,
    CONSTRAINT profiles_role_check CHECK ((role = ANY (ARRAY['owner'::text, 'accountant'::text, 'freight'::text, 'staff'::text, 'mill'::text])))
);

--
-- Name: COLUMN profiles.mill_unit_id; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.profiles.mill_unit_id IS 'For mill people: the one mill whose book they keep. Owner and office: empty (all mills).';

--
-- Name: sawmill_contacts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sawmill_contacts (
    sawmill_id bigint NOT NULL,
    contact_name text,
    phone text,
    notes text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid()
);

--
-- Name: sawmill_rates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sawmill_rates (
    id bigint NOT NULL,
    sawmill_id bigint NOT NULL,
    wood_type text NOT NULL,
    size_grade text,
    unit text NOT NULL,
    rate numeric(12,2) NOT NULL,
    effective_from date DEFAULT ((now() AT TIME ZONE 'Asia/Kolkata'::text))::date NOT NULL,
    change_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    CONSTRAINT sawmill_rates_rate_check CHECK ((rate >= (0)::numeric)),
    CONSTRAINT sawmill_rates_size_grade_check CHECK ((size_grade = ANY (ARRAY['small'::text, 'medium'::text, 'large'::text]))),
    CONSTRAINT sawmill_rates_unit_check CHECK ((unit = ANY (ARRAY['CFT'::text, 'CBM'::text, 'RFT'::text, 'SFT'::text, 'Tons'::text, 'Pieces'::text, 'Quintal'::text, 'Kg'::text])))
);

--
-- Name: sawmill_rates_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.sawmill_rates ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.sawmill_rates_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: sawmill_tax; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sawmill_tax (
    sawmill_id bigint NOT NULL,
    gst_mode text DEFAULT 'none'::text NOT NULL,
    gst_rate numeric(5,2),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT sawmill_tax_check CHECK (((gst_mode = 'none'::text) OR (gst_rate IS NOT NULL))),
    CONSTRAINT sawmill_tax_gst_mode_check CHECK ((gst_mode = ANY (ARRAY['none'::text, 'cgst_sgst'::text, 'igst'::text]))),
    CONSTRAINT sawmill_tax_gst_rate_check CHECK (((gst_rate IS NULL) OR ((gst_rate >= (0)::numeric) AND (gst_rate <= (100)::numeric))))
);

--
-- Name: TABLE sawmill_tax; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.sawmill_tax IS 'Whether a sawmill gives a GST bill, and at what slab. The default for its item rates. Owner only; staff never see it.';

--
-- Name: sawmills; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sawmills (
    id bigint NOT NULL,
    name text NOT NULL,
    place text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    area text,
    CONSTRAINT sawmills_name_check CHECK ((length(TRIM(BOTH FROM name)) > 0))
);

--
-- Name: sawmills_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.sawmills ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.sawmills_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: v_allocations; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.v_allocations WITH (security_invoker='true') AS
 SELECT a.id,
    a.load_id,
    a.sawmill_id,
    a.owner_name,
    a.party_name,
    a.notes,
    a.change_reason,
    a.created_at,
    a.created_by,
    a.updated_at,
    a.updated_by,
    a.reached_at,
    a.loading_done_at,
    a.slip_net_weight_t,
    s.name AS sawmill_name,
    s.place AS sawmill_place,
    s.area AS sawmill_area,
    c.phone AS sawmill_phone,
    ( SELECT count(*) AS count
           FROM public.load_lines x
          WHERE (x.allocation_id = a.id)) AS items_total,
    ( SELECT count(*) AS count
           FROM public.load_lines x
          WHERE ((x.allocation_id = a.id) AND (x.line_status = 'done'::text))) AS items_done,
    ( SELECT count(*) AS count
           FROM public.load_files f
          WHERE ((f.allocation_id = a.id) AND (f.kind = 'Weigh slip'::text))) AS weigh_slips
   FROM ((public.load_allocations a
     JOIN public.sawmills s ON ((s.id = a.sawmill_id)))
     LEFT JOIN public.sawmill_contacts c ON ((c.sawmill_id = s.id)));

--
-- Name: v_balances; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.v_balances AS
SELECT
    NULL::text AS party_kind,
    NULL::bigint AS party_id,
    NULL::bigint AS sawmill_id,
    NULL::text AS name,
    NULL::text AS place,
    NULL::text AS phone,
    NULL::numeric AS total_due,
    NULL::numeric AS total_paid,
    NULL::bigint AS bills,
    NULL::date AS oldest_due;

--
-- Name: v_lines; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.v_lines WITH (security_invoker='true') AS
 SELECT ll.id,
    ll.load_id,
    ll.sawmill_id,
    ll.wood_type,
    ll.unit,
    ll.quantity,
    ll.length_ft,
    ll.size_grade,
    ll.line_status,
    ll.loaded_on,
    ll.notes,
    ll.change_reason,
    ll.created_at,
    ll.created_by,
    ll.updated_at,
    ll.updated_by,
    ll.allocation_id,
    ll.dimensions,
    ll.pieces,
    s.name AS sawmill_name,
    s.place AS sawmill_place,
    s.area AS sawmill_area,
    a.owner_name,
    a.party_name,
    lp.rate,
    lp.adjustment,
        CASE
            WHEN (lp.rate IS NULL) THEN NULL::numeric
            ELSE round(((COALESCE(ll.quantity, (0)::numeric) * lp.rate) + COALESCE(lp.adjustment, (0)::numeric)), 2)
        END AS amount,
    ll.tally_id,
    ll.details,
    lp.gst_mode,
    lp.gst_rate,
        CASE
            WHEN ((lp.rate IS NULL) OR (lp.gst_mode = 'none'::text)) THEN
            CASE
                WHEN (lp.rate IS NULL) THEN NULL::numeric
                ELSE (0)::numeric
            END
            ELSE round(((((COALESCE(ll.quantity, (0)::numeric) * lp.rate) + COALESCE(lp.adjustment, (0)::numeric)) * lp.gst_rate) / (100)::numeric), 2)
        END AS gst_amount,
        CASE
            WHEN (lp.rate IS NULL) THEN NULL::numeric
            ELSE (round(((COALESCE(ll.quantity, (0)::numeric) * lp.rate) + COALESCE(lp.adjustment, (0)::numeric)), 2) +
            CASE
                WHEN (lp.gst_mode = 'none'::text) THEN (0)::numeric
                ELSE round(((((COALESCE(ll.quantity, (0)::numeric) * lp.rate) + COALESCE(lp.adjustment, (0)::numeric)) * lp.gst_rate) / (100)::numeric), 2)
            END)
        END AS amount_with_gst
   FROM (((public.load_lines ll
     JOIN public.load_allocations a ON ((a.id = ll.allocation_id)))
     JOIN public.sawmills s ON ((s.id = ll.sawmill_id)))
     LEFT JOIN public.line_prices lp ON ((lp.line_id = ll.id)));

--
-- Name: v_loads; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.v_loads WITH (security_invoker='true') AS
 SELECT l.id,
    l.load_no,
    l.load_date,
    l.truck_stage,
    l.vehicle_no,
    l.capacity_t,
    l.driver_name,
    l.driver_phone,
    l.transporter_id,
    l.party_id,
    l.destination,
    l.destination_state,
    l.eway_bill_no,
    l.notes,
    l.change_reason,
    l.created_at,
    l.created_by,
    l.updated_at,
    l.updated_by,
    l.net_weight_t,
    l.capacity_cft,
    b.name AS party_name,
    b.city AS party_city,
    b.state AS party_state,
    b.phone AS party_phone,
    tr.name AS transporter_name,
    tr.phone AS transporter_phone,
    COALESCE(ln.n_lines, (0)::bigint) AS lines_total,
    COALESCE(ln.n_done, (0)::bigint) AS lines_done,
    COALESCE(ln.n_mills, (0)::bigint) AS mills_count,
    ln.qty_summary,
    ln.cft_total,
    ln.purchase_total,
        CASE
            WHEN (public.has_perm('expenses'::text) OR public.has_perm('finance'::text)) THEN COALESCE(cs.costs_total, (0)::numeric)
            ELSE NULL::numeric
        END AS costs_total,
        CASE
            WHEN (public.has_perm('expenses'::text) OR public.has_perm('finance'::text)) THEN cs.freight_total
            ELSE NULL::numeric
        END AS freight_total,
        CASE
            WHEN (public.has_perm('expenses'::text) OR public.has_perm('finance'::text)) THEN COALESCE(cs.costs_total, (0)::numeric)
            ELSE NULL::numeric
        END AS transport_total,
    fl.driver_photo,
    fl.licence_doc,
    fl.cbook_doc,
    fl.weigh_slips,
    COALESCE(al.allocs_without_slip, (0)::bigint) AS allocs_without_slip,
    bl.invoice_no,
    bl.invoice_date,
        CASE
            WHEN (bl.sale_rate IS NULL) THEN NULL::numeric
            ELSE round((((COALESCE(bl.sale_qty, (0)::numeric) * bl.sale_rate) + bl.sale_adjustment) + bl.gst_amount), 2)
        END AS invoice_total,
        CASE
            WHEN (bl.invoice_date IS NULL) THEN NULL::date
            ELSE (bl.invoice_date + COALESCE(bl.credit_days, b.credit_days, 30))
        END AS due_date,
    pin.received,
        CASE
            WHEN (NOT public.has_perm('finance'::text)) THEN NULL::text
            WHEN (bl.invoice_no IS NULL) THEN
            CASE
                WHEN (l.truck_stage = ANY (ARRAY['delivered'::text, 'completed'::text])) THEN 'ready_to_bill'::text
                ELSE 'not_ready'::text
            END
            WHEN ((COALESCE(pin.received, (0)::numeric) >= round((((COALESCE(bl.sale_qty, (0)::numeric) * COALESCE(bl.sale_rate, (0)::numeric)) + bl.sale_adjustment) + bl.gst_amount), 2)) AND (COALESCE(bl.sale_rate, (0)::numeric) > (0)::numeric)) THEN 'paid'::text
            WHEN ((COALESCE(pin.received, (0)::numeric) > (0)::numeric) OR ((bl.invoice_date + COALESCE(bl.credit_days, b.credit_days, 30)) < ((now() AT TIME ZONE 'Asia/Kolkata'::text))::date)) THEN 'payment_pending'::text
            ELSE 'billed'::text
        END AS bill_stage,
    r.reviewed_at AS my_reviewed_at,
    la.at AS last_at,
    la.actor AS last_by,
    la.reason AS last_reason,
    la.action AS last_action,
        CASE
            WHEN (r.reviewed_at IS NULL) THEN 'new'::text
            WHEN (la.at > r.reviewed_at) THEN 'edited'::text
            ELSE 'ok'::text
        END AS my_flag
   FROM ((((((((((public.loads l
     LEFT JOIN public.parties b ON ((b.id = l.party_id)))
     LEFT JOIN public.parties tr ON ((tr.id = l.transporter_id)))
     LEFT JOIN LATERAL ( SELECT count(*) AS n_lines,
            count(*) FILTER (WHERE (vl.line_status = 'done'::text)) AS n_done,
            count(DISTINCT vl.sawmill_id) AS n_mills,
            ( SELECT string_agg(((rtrim(to_char(q.total, 'FM999G999G990D999'::text), '.'::text) || ' '::text) || q.unit), ' + '::text ORDER BY q.unit) AS string_agg
                   FROM ( SELECT load_lines.unit,
                            sum(load_lines.quantity) AS total
                           FROM public.load_lines
                          WHERE ((load_lines.load_id = l.id) AND (load_lines.quantity IS NOT NULL))
                          GROUP BY load_lines.unit) q) AS qty_summary,
            sum(vl.quantity) FILTER (WHERE (vl.unit = 'CFT'::text)) AS cft_total,
            sum(vl.amount) AS purchase_total
           FROM public.v_lines vl
          WHERE (vl.load_id = l.id)) ln ON (true))
     LEFT JOIN LATERAL ( SELECT sum(c.amount) AS costs_total,
            sum(c.amount) FILTER (WHERE (c.cost_type = 'Truck Freight'::text)) AS freight_total
           FROM public.load_costs c
          WHERE (c.load_id = l.id)) cs ON (true))
     LEFT JOIN LATERAL ( SELECT bool_or((f.kind = 'Driver with truck'::text)) AS driver_photo,
            bool_or((f.kind = 'Driving licence'::text)) AS licence_doc,
            bool_or((f.kind = 'C-Book / RC'::text)) AS cbook_doc,
            count(*) FILTER (WHERE (f.kind = 'Weigh slip'::text)) AS weigh_slips
           FROM public.load_files f
          WHERE (f.load_id = l.id)) fl ON (true))
     LEFT JOIN LATERAL ( SELECT count(*) AS allocs_without_slip
           FROM public.load_allocations a
          WHERE ((a.load_id = l.id) AND (NOT (EXISTS ( SELECT 1
                   FROM public.load_files f
                  WHERE ((f.allocation_id = a.id) AND (f.kind = 'Weigh slip'::text))))))) al ON (true))
     LEFT JOIN public.load_billing bl ON ((bl.load_id = l.id)))
     LEFT JOIN LATERAL ( SELECT sum(p.amount) AS received
           FROM public.payments p
          WHERE ((p.load_id = l.id) AND (p.party_kind = 'buyer'::text))) pin ON (true))
     LEFT JOIN public.load_reviews r ON (((r.load_id = l.id) AND (r.user_id = ( SELECT auth.uid() AS uid)))))
     LEFT JOIN LATERAL ( SELECT a.at,
            a.actor,
            a.reason,
            a.action
           FROM public.activity a
          WHERE ((a.load_id = l.id) AND a.major)
          ORDER BY a.at DESC, a.id DESC
         LIMIT 1) la ON (true));

--
-- Name: v_mill_cash; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.v_mill_cash WITH (security_invoker='true') AS
 SELECT c.id,
    'cash'::text AS source,
    c.unit_id,
    c.day,
    c.direction,
    c.amount,
    c.category,
    c.supplier_id,
    c.by_owner,
    c.description,
    c.created_at,
    c.created_by,
    c.item,
    c.qty,
    c.qty_unit
   FROM public.mill_cash c
UNION ALL
 SELECT o.id,
    'sale'::text AS source,
    o.unit_id,
    o.day,
    'in'::text AS direction,
    o.amount_received AS amount,
    'Sale'::text AS category,
    NULL::bigint AS supplier_id,
    false AS by_owner,
    (o.item || COALESCE((' · '::text || o.buyer), ''::text)) AS description,
    o.created_at,
    o.created_by,
    NULL::text AS item,
    NULL::numeric AS qty,
    NULL::text AS qty_unit
   FROM public.mill_outgoing o
  WHERE (o.amount_received > (0)::numeric);

--
-- Name: VIEW v_mill_cash; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON VIEW public.v_mill_cash IS 'The mill cash book: cash entries and sale receipts. Running balance = in − out, leaving out advances the owner paid directly.';

--
-- Name: vehicle_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vehicle_runs (
    id bigint NOT NULL,
    vehicle_id bigint NOT NULL,
    day date NOT NULL,
    from_place text,
    to_place text NOT NULL,
    purpose text,
    km_start numeric(10,1),
    km_end numeric(10,1),
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT vehicle_runs_check CHECK (((km_start IS NULL) OR (km_end IS NULL) OR (km_end >= km_start))),
    CONSTRAINT vehicle_runs_from_place_check CHECK (((from_place IS NULL) OR (length(from_place) <= 120))),
    CONSTRAINT vehicle_runs_km_end_check CHECK (((km_end IS NULL) OR (km_end >= (0)::numeric))),
    CONSTRAINT vehicle_runs_km_start_check CHECK (((km_start IS NULL) OR (km_start >= (0)::numeric))),
    CONSTRAINT vehicle_runs_note_check CHECK (((note IS NULL) OR (length(note) <= 500))),
    CONSTRAINT vehicle_runs_purpose_check CHECK (((purpose IS NULL) OR (length(purpose) <= 500))),
    CONSTRAINT vehicle_runs_to_place_check CHECK (((length(TRIM(BOTH FROM to_place)) >= 1) AND (length(TRIM(BOTH FROM to_place)) <= 120)))
);

--
-- Name: TABLE vehicle_runs; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.vehicle_runs IS 'A vehicle''s trips: where it went, what for, optional km readings.';

--
-- Name: vehicle_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.vehicle_runs ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.vehicle_runs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: vehicles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vehicles (
    id bigint NOT NULL,
    vehicle_no text NOT NULL,
    kind text DEFAULT 'van'::text NOT NULL,
    unit_id bigint,
    keeper_id uuid,
    status text DEFAULT 'running'::text NOT NULL,
    notes text,
    active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by uuid DEFAULT auth.uid(),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT vehicles_kind_check CHECK ((kind = ANY (ARRAY['van'::text, 'lorry'::text, 'other'::text]))),
    CONSTRAINT vehicles_notes_check CHECK (((notes IS NULL) OR (length(notes) <= 500))),
    CONSTRAINT vehicles_status_check CHECK ((status = ANY (ARRAY['running'::text, 'repair'::text, 'idle'::text]))),
    CONSTRAINT vehicles_vehicle_no_check CHECK (((length(vehicle_no) >= 2) AND (length(vehicle_no) <= 20)))
);

--
-- Name: TABLE vehicles; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.vehicles IS 'Our vans and lorries. keeper_id is the one person who updates the vehicle (trips, money to the driver).';

--
-- Name: vehicles_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.vehicles ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.vehicles_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

--
-- Name: weekly_targets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.weekly_targets (
    person_id uuid NOT NULL,
    week_start date NOT NULL,
    target text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid DEFAULT auth.uid(),
    CONSTRAINT weekly_targets_target_check CHECK (((length(TRIM(BOTH FROM target)) >= 1) AND (length(TRIM(BOTH FROM target)) <= 1000))),
    CONSTRAINT weekly_targets_week_start_check CHECK ((EXTRACT(dow FROM week_start) = (0)::numeric))
);

--
-- Name: TABLE weekly_targets; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.weekly_targets IS 'The owner''s target for one person for one week (week_start is the Sunday).';

--
-- Name: wood_types; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.wood_types (
    name text NOT NULL,
    sort integer DEFAULT 100 NOT NULL,
    active boolean DEFAULT true NOT NULL,
    CONSTRAINT wood_types_name_check CHECK ((length(TRIM(BOTH FROM name)) > 0))
);

--
-- Name: activity activity_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activity
    ADD CONSTRAINT activity_pkey PRIMARY KEY (id);

--
-- Name: app_settings app_settings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.app_settings
    ADD CONSTRAINT app_settings_pkey PRIMARY KEY (key);

--
-- Name: attendance_history attendance_history_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attendance_history
    ADD CONSTRAINT attendance_history_pkey PRIMARY KEY (id);

--
-- Name: attendance attendance_person_id_day_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attendance
    ADD CONSTRAINT attendance_person_id_day_key UNIQUE (person_id, day);

--
-- Name: attendance attendance_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attendance
    ADD CONSTRAINT attendance_pkey PRIMARY KEY (id);

--
-- Name: day_visits day_visits_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.day_visits
    ADD CONSTRAINT day_visits_pkey PRIMARY KEY (id);

--
-- Name: expense_categories expense_categories_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.expense_categories
    ADD CONSTRAINT expense_categories_pkey PRIMARY KEY (name);

--
-- Name: holidays holidays_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.holidays
    ADD CONSTRAINT holidays_pkey PRIMARY KEY (day);

--
-- Name: line_prices line_prices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.line_prices
    ADD CONSTRAINT line_prices_pkey PRIMARY KEY (line_id);

--
-- Name: load_allocations load_allocations_load_id_sawmill_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_allocations
    ADD CONSTRAINT load_allocations_load_id_sawmill_id_key UNIQUE (load_id, sawmill_id);

--
-- Name: load_allocations load_allocations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_allocations
    ADD CONSTRAINT load_allocations_pkey PRIMARY KEY (id);

--
-- Name: load_billing load_billing_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_billing
    ADD CONSTRAINT load_billing_pkey PRIMARY KEY (load_id);

--
-- Name: load_costs load_costs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_costs
    ADD CONSTRAINT load_costs_pkey PRIMARY KEY (id);

--
-- Name: load_files load_files_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_files
    ADD CONSTRAINT load_files_pkey PRIMARY KEY (id);

--
-- Name: load_files load_files_storage_path_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_files
    ADD CONSTRAINT load_files_storage_path_key UNIQUE (storage_path);

--
-- Name: load_lines load_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_lines
    ADD CONSTRAINT load_lines_pkey PRIMARY KEY (id);

--
-- Name: load_reviews load_reviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_reviews
    ADD CONSTRAINT load_reviews_pkey PRIMARY KEY (load_id, user_id);

--
-- Name: load_tallies load_tallies_allocation_id_wood_type_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_tallies
    ADD CONSTRAINT load_tallies_allocation_id_wood_type_key UNIQUE (allocation_id, wood_type);

--
-- Name: load_tallies load_tallies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_tallies
    ADD CONSTRAINT load_tallies_pkey PRIMARY KEY (id);

--
-- Name: loads loads_load_no_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.loads
    ADD CONSTRAINT loads_load_no_key UNIQUE (load_no);

--
-- Name: loads loads_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.loads
    ADD CONSTRAINT loads_pkey PRIMARY KEY (id);

--
-- Name: mill_attendance mill_attendance_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_attendance
    ADD CONSTRAINT mill_attendance_pkey PRIMARY KEY (id);

--
-- Name: mill_attendance mill_attendance_worker_id_day_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_attendance
    ADD CONSTRAINT mill_attendance_worker_id_day_key UNIQUE (worker_id, day);

--
-- Name: mill_cash mill_cash_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_cash
    ADD CONSTRAINT mill_cash_pkey PRIMARY KEY (id);

--
-- Name: mill_days mill_days_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_days
    ADD CONSTRAINT mill_days_pkey PRIMARY KEY (id);

--
-- Name: mill_days mill_days_unit_id_day_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_days
    ADD CONSTRAINT mill_days_unit_id_day_key UNIQUE (unit_id, day);

--
-- Name: mill_expenses mill_expenses_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_expenses
    ADD CONSTRAINT mill_expenses_pkey PRIMARY KEY (id);

--
-- Name: mill_history mill_history_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_history
    ADD CONSTRAINT mill_history_pkey PRIMARY KEY (id);

--
-- Name: mill_incoming mill_incoming_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_incoming
    ADD CONSTRAINT mill_incoming_pkey PRIMARY KEY (id);

--
-- Name: mill_labour mill_labour_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_labour
    ADD CONSTRAINT mill_labour_pkey PRIMARY KEY (id);

--
-- Name: mill_outgoing mill_outgoing_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_outgoing
    ADD CONSTRAINT mill_outgoing_pkey PRIMARY KEY (id);

--
-- Name: mill_production mill_production_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_production
    ADD CONSTRAINT mill_production_pkey PRIMARY KEY (id);

--
-- Name: mill_stock mill_stock_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_stock
    ADD CONSTRAINT mill_stock_pkey PRIMARY KEY (id);

--
-- Name: mill_stock mill_stock_unit_id_day_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_stock
    ADD CONSTRAINT mill_stock_unit_id_day_key UNIQUE (unit_id, day);

--
-- Name: mill_suppliers mill_suppliers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_suppliers
    ADD CONSTRAINT mill_suppliers_pkey PRIMARY KEY (id);

--
-- Name: mill_units mill_units_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_units
    ADD CONSTRAINT mill_units_pkey PRIMARY KEY (id);

--
-- Name: mill_workers mill_workers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_workers
    ADD CONSTRAINT mill_workers_pkey PRIMARY KEY (id);

--
-- Name: parties parties_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.parties
    ADD CONSTRAINT parties_pkey PRIMARY KEY (id);

--
-- Name: password_resets password_resets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.password_resets
    ADD CONSTRAINT password_resets_pkey PRIMARY KEY (id);

--
-- Name: payments payments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_pkey PRIMARY KEY (id);

--
-- Name: profiles profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.profiles
    ADD CONSTRAINT profiles_pkey PRIMARY KEY (id);

--
-- Name: sawmill_contacts sawmill_contacts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmill_contacts
    ADD CONSTRAINT sawmill_contacts_pkey PRIMARY KEY (sawmill_id);

--
-- Name: sawmill_rates sawmill_rates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmill_rates
    ADD CONSTRAINT sawmill_rates_pkey PRIMARY KEY (id);

--
-- Name: sawmill_tax sawmill_tax_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmill_tax
    ADD CONSTRAINT sawmill_tax_pkey PRIMARY KEY (sawmill_id);

--
-- Name: sawmills sawmills_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmills
    ADD CONSTRAINT sawmills_pkey PRIMARY KEY (id);

--
-- Name: vehicle_runs vehicle_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vehicle_runs
    ADD CONSTRAINT vehicle_runs_pkey PRIMARY KEY (id);

--
-- Name: vehicles vehicles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vehicles
    ADD CONSTRAINT vehicles_pkey PRIMARY KEY (id);

--
-- Name: weekly_targets weekly_targets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.weekly_targets
    ADD CONSTRAINT weekly_targets_pkey PRIMARY KEY (person_id, week_start);

--
-- Name: wood_types wood_types_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.wood_types
    ADD CONSTRAINT wood_types_pkey PRIMARY KEY (name);

--
-- Name: activity_at_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX activity_at_idx ON public.activity USING btree (at DESC);

--
-- Name: activity_load_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX activity_load_idx ON public.activity USING btree (load_id, at DESC);

--
-- Name: activity_major_load; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX activity_major_load ON public.activity USING btree (load_id, at DESC) WHERE major;

--
-- Name: attendance_history_person_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX attendance_history_person_day ON public.attendance_history USING btree (person_id, day);

--
-- Name: day_visits_person_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX day_visits_person_day ON public.day_visits USING btree (person_id, day);

--
-- Name: load_allocations_load_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX load_allocations_load_idx ON public.load_allocations USING btree (load_id);

--
-- Name: load_costs_load_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX load_costs_load_idx ON public.load_costs USING btree (load_id);

--
-- Name: load_files_load_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX load_files_load_idx ON public.load_files USING btree (load_id);

--
-- Name: load_lines_alloc_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX load_lines_alloc_idx ON public.load_lines USING btree (allocation_id);

--
-- Name: load_lines_load_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX load_lines_load_idx ON public.load_lines USING btree (load_id);

--
-- Name: load_lines_mill_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX load_lines_mill_idx ON public.load_lines USING btree (sawmill_id);

--
-- Name: load_lines_tally_size_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX load_lines_tally_size_idx ON public.load_lines USING btree (tally_id, size_grade) WHERE (tally_id IS NOT NULL);

--
-- Name: load_tallies_load_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX load_tallies_load_idx ON public.load_tallies USING btree (load_id);

--
-- Name: loads_date_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX loads_date_idx ON public.loads USING btree (load_date DESC, id DESC);

--
-- Name: loads_party_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX loads_party_idx ON public.loads USING btree (party_id);

--
-- Name: loads_trans_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX loads_trans_idx ON public.loads USING btree (transporter_id);

--
-- Name: mill_attendance_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_attendance_day ON public.mill_attendance USING btree (day);

--
-- Name: mill_cash_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_cash_day ON public.mill_cash USING btree (unit_id, day);

--
-- Name: mill_cash_supplier; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_cash_supplier ON public.mill_cash USING btree (supplier_id);

--
-- Name: mill_expenses_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_expenses_day ON public.mill_expenses USING btree (day);

--
-- Name: mill_expenses_vehicle_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_expenses_vehicle_day ON public.mill_expenses USING btree (vehicle_id, day);

--
-- Name: mill_history_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_history_day ON public.mill_history USING btree (entity, day);

--
-- Name: mill_incoming_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_incoming_day ON public.mill_incoming USING btree (unit_id, day);

--
-- Name: mill_incoming_supplier; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_incoming_supplier ON public.mill_incoming USING btree (supplier_id);

--
-- Name: mill_labour_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_labour_day ON public.mill_labour USING btree (unit_id, day);

--
-- Name: mill_outgoing_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_outgoing_day ON public.mill_outgoing USING btree (unit_id, day);

--
-- Name: mill_production_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX mill_production_day ON public.mill_production USING btree (unit_id, day);

--
-- Name: mill_suppliers_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX mill_suppliers_name ON public.mill_suppliers USING btree (unit_id, lower(TRIM(BOTH FROM name)));

--
-- Name: mill_units_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX mill_units_name ON public.mill_units USING btree (lower(TRIM(BOTH FROM name)));

--
-- Name: mill_workers_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX mill_workers_name ON public.mill_workers USING btree (unit_id, lower(TRIM(BOTH FROM name)));

--
-- Name: password_resets_profile; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX password_resets_profile ON public.password_resets USING btree (profile_id, requested_at DESC);

--
-- Name: payments_load_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_load_idx ON public.payments USING btree (load_id);

--
-- Name: payments_mill_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_mill_idx ON public.payments USING btree (sawmill_id);

--
-- Name: payments_party_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX payments_party_idx ON public.payments USING btree (party_id);

--
-- Name: sawmill_rates_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sawmill_rates_idx ON public.sawmill_rates USING btree (sawmill_id, wood_type, unit, effective_from DESC);

--
-- Name: vehicle_runs_vehicle_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX vehicle_runs_vehicle_day ON public.vehicle_runs USING btree (vehicle_id, day);

--
-- Name: vehicles_no; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX vehicles_no ON public.vehicles USING btree (vehicle_no);

--
-- Name: v_balances _RETURN; Type: RULE; Schema: public; Owner: -
--

CREATE OR REPLACE VIEW public.v_balances WITH (security_invoker='true') AS
 SELECT 'buyer'::text AS party_kind,
    p.id AS party_id,
    NULL::bigint AS sawmill_id,
    p.name,
    p.city AS place,
    p.phone,
    COALESCE(sum(vl.invoice_total), (0)::numeric) AS total_due,
    COALESCE(( SELECT sum(x.amount) AS sum
           FROM public.payments x
          WHERE ((x.party_kind = 'buyer'::text) AND (x.party_id = p.id))), (0)::numeric) AS total_paid,
    count(vl.id) FILTER (WHERE (vl.invoice_no IS NOT NULL)) AS bills,
    min(vl.due_date) FILTER (WHERE (vl.bill_stage = ANY (ARRAY['billed'::text, 'payment_pending'::text]))) AS oldest_due
   FROM (public.parties p
     LEFT JOIN public.v_loads vl ON ((vl.party_id = p.id)))
  WHERE ((p.kind = 'buyer'::text) AND public.has_perm('finance'::text))
  GROUP BY p.id
UNION ALL
 SELECT 'mill'::text AS party_kind,
    NULL::bigint AS party_id,
    s.id AS sawmill_id,
    s.name,
    s.place,
    c.phone,
    COALESCE(( SELECT sum(z.amount_with_gst) AS sum
           FROM public.v_lines z
          WHERE (z.sawmill_id = s.id)), (0)::numeric) AS total_due,
    COALESCE(( SELECT sum(x.amount) AS sum
           FROM public.payments x
          WHERE ((x.party_kind = 'mill'::text) AND (x.sawmill_id = s.id))), (0)::numeric) AS total_paid,
    ( SELECT count(DISTINCT z.load_id) AS count
           FROM public.load_lines z
          WHERE (z.sawmill_id = s.id)) AS bills,
    NULL::date AS oldest_due
   FROM (public.sawmills s
     LEFT JOIN public.sawmill_contacts c ON ((c.sawmill_id = s.id)))
  WHERE public.has_perm('finance'::text)
UNION ALL
 SELECT 'transporter'::text AS party_kind,
    p.id AS party_id,
    NULL::bigint AS sawmill_id,
    p.name,
    p.city AS place,
    p.phone,
    COALESCE(( SELECT sum(c.amount) AS sum
           FROM (public.load_costs c
             JOIN public.loads z ON ((z.id = c.load_id)))
          WHERE ((z.transporter_id = p.id) AND (c.cost_type = 'Truck Freight'::text))), (0)::numeric) AS total_due,
    COALESCE(( SELECT sum(x.amount) AS sum
           FROM public.payments x
          WHERE ((x.party_kind = 'transporter'::text) AND (x.party_id = p.id))), (0)::numeric) AS total_paid,
    ( SELECT count(*) AS count
           FROM public.loads z
          WHERE (z.transporter_id = p.id)) AS bills,
    NULL::date AS oldest_due
   FROM public.parties p
  WHERE ((p.kind = 'transporter'::text) AND public.has_perm('finance'::text));

--
-- Name: attendance attendance_history_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER attendance_history_log AFTER DELETE OR UPDATE ON public.attendance FOR EACH ROW EXECUTE FUNCTION public.v2_day_history();

--
-- Name: attendance attendance_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER attendance_rules BEFORE INSERT OR DELETE OR UPDATE ON public.attendance FOR EACH ROW EXECUTE FUNCTION public.v2_day_rules();

--
-- Name: load_billing billing_gst; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER billing_gst BEFORE INSERT OR UPDATE ON public.load_billing FOR EACH ROW EXECUTE FUNCTION public.v2_bill_gst();

--
-- Name: load_billing billing_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER billing_log AFTER INSERT OR DELETE OR UPDATE ON public.load_billing FOR EACH ROW EXECUTE FUNCTION public.v2_log('finance');

--
-- Name: load_billing billing_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER billing_stamp BEFORE INSERT OR UPDATE ON public.load_billing FOR EACH ROW EXECUTE FUNCTION public.v2_stamp();

--
-- Name: day_visits day_visits_history_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER day_visits_history_log AFTER DELETE OR UPDATE ON public.day_visits FOR EACH ROW EXECUTE FUNCTION public.v2_day_history();

--
-- Name: day_visits day_visits_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER day_visits_rules BEFORE INSERT OR DELETE OR UPDATE ON public.day_visits FOR EACH ROW EXECUTE FUNCTION public.v2_day_rules();

--
-- Name: line_prices line_prices_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER line_prices_log AFTER INSERT OR DELETE OR UPDATE ON public.line_prices FOR EACH ROW EXECUTE FUNCTION public.v2_log('finance');

--
-- Name: line_prices line_prices_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER line_prices_stamp BEFORE INSERT OR UPDATE ON public.line_prices FOR EACH ROW EXECUTE FUNCTION public.v2_stamp();

--
-- Name: load_allocations load_allocations_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_allocations_log AFTER INSERT OR DELETE OR UPDATE ON public.load_allocations FOR EACH ROW EXECUTE FUNCTION public.v2_log('all');

--
-- Name: load_allocations load_allocations_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_allocations_rules BEFORE INSERT OR DELETE OR UPDATE ON public.load_allocations FOR EACH ROW EXECUTE FUNCTION public.v2_alloc_rules();

--
-- Name: load_allocations load_allocations_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_allocations_stamp BEFORE UPDATE ON public.load_allocations FOR EACH ROW EXECUTE FUNCTION public.v2_stamp();

--
-- Name: load_costs load_costs_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_costs_log AFTER INSERT OR DELETE OR UPDATE ON public.load_costs FOR EACH ROW EXECUTE FUNCTION public.v2_log('expenses');

--
-- Name: load_costs load_costs_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_costs_rules BEFORE INSERT OR UPDATE ON public.load_costs FOR EACH ROW EXECUTE FUNCTION public.v2_expense_rules();

--
-- Name: load_costs load_costs_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_costs_stamp BEFORE UPDATE ON public.load_costs FOR EACH ROW EXECUTE FUNCTION public.v2_stamp();

--
-- Name: load_files load_files_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_files_log AFTER INSERT OR DELETE ON public.load_files FOR EACH ROW EXECUTE FUNCTION public.v2_log('all');

--
-- Name: load_files load_files_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_files_rules BEFORE INSERT OR UPDATE ON public.load_files FOR EACH ROW EXECUTE FUNCTION public.v2_file_rules();

--
-- Name: load_lines load_lines_alloc; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_lines_alloc BEFORE INSERT OR UPDATE OF allocation_id, load_id, sawmill_id ON public.load_lines FOR EACH ROW EXECUTE FUNCTION public.v2_item_alloc();

--
-- Name: load_lines load_lines_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_lines_log AFTER INSERT OR DELETE OR UPDATE ON public.load_lines FOR EACH ROW EXECUTE FUNCTION public.v2_log('all');

--
-- Name: load_lines load_lines_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_lines_rules BEFORE INSERT OR DELETE OR UPDATE ON public.load_lines FOR EACH ROW EXECUTE FUNCTION public.v2_line_rules();

--
-- Name: load_lines load_lines_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_lines_stamp BEFORE UPDATE ON public.load_lines FOR EACH ROW EXECUTE FUNCTION public.v2_stamp();

--
-- Name: load_tallies load_tallies_items; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_tallies_items AFTER INSERT OR UPDATE ON public.load_tallies FOR EACH ROW EXECUTE FUNCTION public.v2_tally_items();

--
-- Name: load_tallies load_tallies_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_tallies_log AFTER INSERT OR DELETE OR UPDATE ON public.load_tallies FOR EACH ROW EXECUTE FUNCTION public.v2_log('all');

--
-- Name: load_tallies load_tallies_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_tallies_rules BEFORE INSERT OR DELETE OR UPDATE ON public.load_tallies FOR EACH ROW EXECUTE FUNCTION public.v2_tally_rules();

--
-- Name: load_tallies load_tallies_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER load_tallies_stamp BEFORE UPDATE ON public.load_tallies FOR EACH ROW EXECUTE FUNCTION public.v2_stamp();

--
-- Name: loads loads_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER loads_log AFTER INSERT OR DELETE OR UPDATE ON public.loads FOR EACH ROW EXECUTE FUNCTION public.v2_log('all');

--
-- Name: loads loads_stage_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER loads_stage_rules BEFORE INSERT OR UPDATE ON public.loads FOR EACH ROW EXECUTE FUNCTION public.v2_stage_rules();

--
-- Name: loads loads_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER loads_stamp BEFORE UPDATE ON public.loads FOR EACH ROW EXECUTE FUNCTION public.v2_stamp();

--
-- Name: mill_attendance mill_attendance_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_attendance_history AFTER DELETE OR UPDATE ON public.mill_attendance FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: mill_attendance mill_attendance_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_attendance_rules BEFORE INSERT OR DELETE OR UPDATE ON public.mill_attendance FOR EACH ROW EXECUTE FUNCTION public.v2_mill_rules();

--
-- Name: mill_cash mill_cash_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_cash_history AFTER DELETE OR UPDATE ON public.mill_cash FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: mill_cash mill_cash_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_cash_rules BEFORE INSERT OR DELETE OR UPDATE ON public.mill_cash FOR EACH ROW EXECUTE FUNCTION public.v2_mill_rules();

--
-- Name: mill_days mill_days_check; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_days_check BEFORE INSERT OR UPDATE ON public.mill_days FOR EACH ROW EXECUTE FUNCTION public.v2_mill_day_check();

--
-- Name: mill_days mill_days_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_days_history AFTER DELETE OR UPDATE ON public.mill_days FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: mill_days mill_days_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_days_rules BEFORE INSERT OR DELETE OR UPDATE ON public.mill_days FOR EACH ROW EXECUTE FUNCTION public.v2_mill_rules();

--
-- Name: mill_expenses mill_expenses_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_expenses_history AFTER DELETE OR UPDATE ON public.mill_expenses FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: mill_expenses mill_expenses_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_expenses_rules BEFORE INSERT OR DELETE OR UPDATE ON public.mill_expenses FOR EACH ROW EXECUTE FUNCTION public.v2_mill_rules();

--
-- Name: mill_incoming mill_incoming_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_incoming_history AFTER DELETE OR UPDATE ON public.mill_incoming FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: mill_incoming mill_incoming_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_incoming_rules BEFORE INSERT OR DELETE OR UPDATE ON public.mill_incoming FOR EACH ROW EXECUTE FUNCTION public.v2_mill_rules();

--
-- Name: mill_labour mill_labour_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_labour_history AFTER DELETE OR UPDATE ON public.mill_labour FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: mill_labour mill_labour_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_labour_rules BEFORE INSERT OR DELETE OR UPDATE ON public.mill_labour FOR EACH ROW EXECUTE FUNCTION public.v2_mill_rules();

--
-- Name: mill_outgoing mill_outgoing_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_outgoing_history AFTER DELETE OR UPDATE ON public.mill_outgoing FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: mill_outgoing mill_outgoing_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_outgoing_rules BEFORE INSERT OR DELETE OR UPDATE ON public.mill_outgoing FOR EACH ROW EXECUTE FUNCTION public.v2_mill_rules();

--
-- Name: mill_production mill_production_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_production_history AFTER DELETE OR UPDATE ON public.mill_production FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: mill_production mill_production_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_production_rules BEFORE INSERT OR DELETE OR UPDATE ON public.mill_production FOR EACH ROW EXECUTE FUNCTION public.v2_mill_rules();

--
-- Name: mill_stock mill_stock_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_stock_history AFTER DELETE OR UPDATE ON public.mill_stock FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: mill_stock mill_stock_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_stock_stamp BEFORE UPDATE ON public.mill_stock FOR EACH ROW EXECUTE FUNCTION public.v2_mill_stamp();

--
-- Name: mill_suppliers mill_suppliers_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_suppliers_stamp BEFORE UPDATE ON public.mill_suppliers FOR EACH ROW EXECUTE FUNCTION public.v2_mill_stamp();

--
-- Name: mill_workers mill_workers_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER mill_workers_stamp BEFORE UPDATE ON public.mill_workers FOR EACH ROW EXECUTE FUNCTION public.v2_mill_stamp();

--
-- Name: payments payments_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER payments_log AFTER INSERT OR DELETE OR UPDATE ON public.payments FOR EACH ROW EXECUTE FUNCTION public.v2_log('finance');

--
-- Name: payments payments_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER payments_stamp BEFORE UPDATE ON public.payments FOR EACH ROW EXECUTE FUNCTION public.v2_stamp();

--
-- Name: profiles profiles_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER profiles_guard BEFORE UPDATE ON public.profiles FOR EACH ROW EXECUTE FUNCTION public.v2_profile_guard();

--
-- Name: profiles profiles_mill_perms; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER profiles_mill_perms BEFORE INSERT OR UPDATE ON public.profiles FOR EACH ROW EXECUTE FUNCTION public.v2_mill_role_perms();

--
-- Name: sawmill_contacts sawmill_contacts_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER sawmill_contacts_stamp BEFORE UPDATE ON public.sawmill_contacts FOR EACH ROW EXECUTE FUNCTION public.v2_contact_stamp();

--
-- Name: sawmill_rates sawmill_rates_log; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER sawmill_rates_log AFTER INSERT ON public.sawmill_rates FOR EACH ROW EXECUTE FUNCTION public.v2_log('finance');

--
-- Name: sawmill_tax sawmill_tax_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER sawmill_tax_stamp BEFORE UPDATE ON public.sawmill_tax FOR EACH ROW EXECUTE FUNCTION public.v2_mill_stamp();

--
-- Name: vehicle_runs vehicle_runs_history; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER vehicle_runs_history AFTER DELETE OR UPDATE ON public.vehicle_runs FOR EACH ROW EXECUTE FUNCTION public.v2_mill_history();

--
-- Name: vehicle_runs vehicle_runs_rules; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER vehicle_runs_rules BEFORE INSERT OR DELETE OR UPDATE ON public.vehicle_runs FOR EACH ROW EXECUTE FUNCTION public.v2_mill_rules();

--
-- Name: vehicles vehicles_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER vehicles_stamp BEFORE INSERT OR UPDATE ON public.vehicles FOR EACH ROW EXECUTE FUNCTION public.v2_mill_stamp();

--
-- Name: weekly_targets weekly_targets_stamp; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER weekly_targets_stamp BEFORE UPDATE ON public.weekly_targets FOR EACH ROW EXECUTE FUNCTION public.v2_target_stamp();

--
-- Name: attendance attendance_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attendance
    ADD CONSTRAINT attendance_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: attendance attendance_person_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attendance
    ADD CONSTRAINT attendance_person_id_fkey FOREIGN KEY (person_id) REFERENCES public.profiles(id) ON DELETE CASCADE;

--
-- Name: attendance attendance_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.attendance
    ADD CONSTRAINT attendance_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: day_visits day_visits_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.day_visits
    ADD CONSTRAINT day_visits_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: day_visits day_visits_person_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.day_visits
    ADD CONSTRAINT day_visits_person_id_fkey FOREIGN KEY (person_id) REFERENCES public.profiles(id) ON DELETE CASCADE;

--
-- Name: day_visits day_visits_sawmill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.day_visits
    ADD CONSTRAINT day_visits_sawmill_id_fkey FOREIGN KEY (sawmill_id) REFERENCES public.sawmills(id) ON DELETE SET NULL;

--
-- Name: day_visits day_visits_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.day_visits
    ADD CONSTRAINT day_visits_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: holidays holidays_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.holidays
    ADD CONSTRAINT holidays_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: line_prices line_prices_line_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.line_prices
    ADD CONSTRAINT line_prices_line_id_fkey FOREIGN KEY (line_id) REFERENCES public.load_lines(id) ON DELETE CASCADE;

--
-- Name: line_prices line_prices_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.line_prices
    ADD CONSTRAINT line_prices_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_allocations load_allocations_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_allocations
    ADD CONSTRAINT load_allocations_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_allocations load_allocations_load_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_allocations
    ADD CONSTRAINT load_allocations_load_id_fkey FOREIGN KEY (load_id) REFERENCES public.loads(id) ON DELETE CASCADE;

--
-- Name: load_allocations load_allocations_sawmill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_allocations
    ADD CONSTRAINT load_allocations_sawmill_id_fkey FOREIGN KEY (sawmill_id) REFERENCES public.sawmills(id) ON DELETE RESTRICT;

--
-- Name: load_allocations load_allocations_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_allocations
    ADD CONSTRAINT load_allocations_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_billing load_billing_load_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_billing
    ADD CONSTRAINT load_billing_load_id_fkey FOREIGN KEY (load_id) REFERENCES public.loads(id) ON DELETE CASCADE;

--
-- Name: load_billing load_billing_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_billing
    ADD CONSTRAINT load_billing_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_costs load_costs_allocation_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_costs
    ADD CONSTRAINT load_costs_allocation_fk FOREIGN KEY (allocation_id) REFERENCES public.load_allocations(id) ON DELETE SET NULL;

--
-- Name: load_costs load_costs_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_costs
    ADD CONSTRAINT load_costs_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_costs load_costs_load_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_costs
    ADD CONSTRAINT load_costs_load_id_fkey FOREIGN KEY (load_id) REFERENCES public.loads(id) ON DELETE CASCADE;

--
-- Name: load_costs load_costs_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_costs
    ADD CONSTRAINT load_costs_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_files load_files_allocation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_files
    ADD CONSTRAINT load_files_allocation_id_fkey FOREIGN KEY (allocation_id) REFERENCES public.load_allocations(id) ON DELETE CASCADE;

--
-- Name: load_files load_files_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_files
    ADD CONSTRAINT load_files_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_files load_files_load_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_files
    ADD CONSTRAINT load_files_load_id_fkey FOREIGN KEY (load_id) REFERENCES public.loads(id) ON DELETE CASCADE;

--
-- Name: load_lines load_lines_allocation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_lines
    ADD CONSTRAINT load_lines_allocation_id_fkey FOREIGN KEY (allocation_id) REFERENCES public.load_allocations(id) ON DELETE CASCADE;

--
-- Name: load_lines load_lines_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_lines
    ADD CONSTRAINT load_lines_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_lines load_lines_load_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_lines
    ADD CONSTRAINT load_lines_load_id_fkey FOREIGN KEY (load_id) REFERENCES public.loads(id) ON DELETE CASCADE;

--
-- Name: load_lines load_lines_sawmill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_lines
    ADD CONSTRAINT load_lines_sawmill_id_fkey FOREIGN KEY (sawmill_id) REFERENCES public.sawmills(id) ON DELETE RESTRICT;

--
-- Name: load_lines load_lines_tally_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_lines
    ADD CONSTRAINT load_lines_tally_id_fkey FOREIGN KEY (tally_id) REFERENCES public.load_tallies(id) ON DELETE CASCADE;

--
-- Name: load_lines load_lines_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_lines
    ADD CONSTRAINT load_lines_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_reviews load_reviews_load_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_reviews
    ADD CONSTRAINT load_reviews_load_id_fkey FOREIGN KEY (load_id) REFERENCES public.loads(id) ON DELETE CASCADE;

--
-- Name: load_reviews load_reviews_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_reviews
    ADD CONSTRAINT load_reviews_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.profiles(id) ON DELETE CASCADE;

--
-- Name: load_tallies load_tallies_allocation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_tallies
    ADD CONSTRAINT load_tallies_allocation_id_fkey FOREIGN KEY (allocation_id) REFERENCES public.load_allocations(id) ON DELETE CASCADE;

--
-- Name: load_tallies load_tallies_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_tallies
    ADD CONSTRAINT load_tallies_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: load_tallies load_tallies_load_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_tallies
    ADD CONSTRAINT load_tallies_load_id_fkey FOREIGN KEY (load_id) REFERENCES public.loads(id) ON DELETE CASCADE;

--
-- Name: load_tallies load_tallies_sawmill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_tallies
    ADD CONSTRAINT load_tallies_sawmill_id_fkey FOREIGN KEY (sawmill_id) REFERENCES public.sawmills(id) ON DELETE RESTRICT;

--
-- Name: load_tallies load_tallies_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.load_tallies
    ADD CONSTRAINT load_tallies_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: loads loads_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.loads
    ADD CONSTRAINT loads_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: loads loads_party_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.loads
    ADD CONSTRAINT loads_party_id_fkey FOREIGN KEY (party_id) REFERENCES public.parties(id) ON DELETE RESTRICT;

--
-- Name: loads loads_transporter_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.loads
    ADD CONSTRAINT loads_transporter_id_fkey FOREIGN KEY (transporter_id) REFERENCES public.parties(id) ON DELETE RESTRICT;

--
-- Name: loads loads_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.loads
    ADD CONSTRAINT loads_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_attendance mill_attendance_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_attendance
    ADD CONSTRAINT mill_attendance_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_attendance mill_attendance_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_attendance
    ADD CONSTRAINT mill_attendance_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_attendance mill_attendance_worker_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_attendance
    ADD CONSTRAINT mill_attendance_worker_id_fkey FOREIGN KEY (worker_id) REFERENCES public.mill_workers(id) ON DELETE RESTRICT;

--
-- Name: mill_cash mill_cash_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_cash
    ADD CONSTRAINT mill_cash_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_cash mill_cash_supplier_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_cash
    ADD CONSTRAINT mill_cash_supplier_id_fkey FOREIGN KEY (supplier_id) REFERENCES public.mill_suppliers(id) ON DELETE RESTRICT;

--
-- Name: mill_cash mill_cash_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_cash
    ADD CONSTRAINT mill_cash_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE RESTRICT;

--
-- Name: mill_cash mill_cash_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_cash
    ADD CONSTRAINT mill_cash_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_days mill_days_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_days
    ADD CONSTRAINT mill_days_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_days mill_days_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_days
    ADD CONSTRAINT mill_days_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE RESTRICT;

--
-- Name: mill_days mill_days_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_days
    ADD CONSTRAINT mill_days_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_expenses mill_expenses_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_expenses
    ADD CONSTRAINT mill_expenses_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_expenses mill_expenses_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_expenses
    ADD CONSTRAINT mill_expenses_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE SET NULL;

--
-- Name: mill_expenses mill_expenses_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_expenses
    ADD CONSTRAINT mill_expenses_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_expenses mill_expenses_vehicle_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_expenses
    ADD CONSTRAINT mill_expenses_vehicle_id_fkey FOREIGN KEY (vehicle_id) REFERENCES public.vehicles(id) ON DELETE RESTRICT;

--
-- Name: mill_incoming mill_incoming_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_incoming
    ADD CONSTRAINT mill_incoming_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_incoming mill_incoming_supplier_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_incoming
    ADD CONSTRAINT mill_incoming_supplier_id_fkey FOREIGN KEY (supplier_id) REFERENCES public.mill_suppliers(id) ON DELETE RESTRICT;

--
-- Name: mill_incoming mill_incoming_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_incoming
    ADD CONSTRAINT mill_incoming_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE RESTRICT;

--
-- Name: mill_incoming mill_incoming_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_incoming
    ADD CONSTRAINT mill_incoming_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_labour mill_labour_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_labour
    ADD CONSTRAINT mill_labour_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_labour mill_labour_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_labour
    ADD CONSTRAINT mill_labour_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE RESTRICT;

--
-- Name: mill_labour mill_labour_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_labour
    ADD CONSTRAINT mill_labour_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_outgoing mill_outgoing_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_outgoing
    ADD CONSTRAINT mill_outgoing_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_outgoing mill_outgoing_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_outgoing
    ADD CONSTRAINT mill_outgoing_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE RESTRICT;

--
-- Name: mill_outgoing mill_outgoing_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_outgoing
    ADD CONSTRAINT mill_outgoing_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_production mill_production_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_production
    ADD CONSTRAINT mill_production_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_production mill_production_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_production
    ADD CONSTRAINT mill_production_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE RESTRICT;

--
-- Name: mill_production mill_production_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_production
    ADD CONSTRAINT mill_production_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_stock mill_stock_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_stock
    ADD CONSTRAINT mill_stock_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_stock mill_stock_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_stock
    ADD CONSTRAINT mill_stock_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE RESTRICT;

--
-- Name: mill_stock mill_stock_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_stock
    ADD CONSTRAINT mill_stock_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_suppliers mill_suppliers_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_suppliers
    ADD CONSTRAINT mill_suppliers_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_suppliers mill_suppliers_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_suppliers
    ADD CONSTRAINT mill_suppliers_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE RESTRICT;

--
-- Name: mill_suppliers mill_suppliers_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_suppliers
    ADD CONSTRAINT mill_suppliers_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_units mill_units_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_units
    ADD CONSTRAINT mill_units_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_workers mill_workers_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_workers
    ADD CONSTRAINT mill_workers_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: mill_workers mill_workers_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_workers
    ADD CONSTRAINT mill_workers_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE RESTRICT;

--
-- Name: mill_workers mill_workers_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mill_workers
    ADD CONSTRAINT mill_workers_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: parties parties_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.parties
    ADD CONSTRAINT parties_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: password_resets password_resets_approved_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.password_resets
    ADD CONSTRAINT password_resets_approved_by_fkey FOREIGN KEY (approved_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: password_resets password_resets_profile_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.password_resets
    ADD CONSTRAINT password_resets_profile_id_fkey FOREIGN KEY (profile_id) REFERENCES public.profiles(id) ON DELETE CASCADE;

--
-- Name: payments payments_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: payments payments_load_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_load_id_fkey FOREIGN KEY (load_id) REFERENCES public.loads(id) ON DELETE SET NULL;

--
-- Name: payments payments_party_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_party_id_fkey FOREIGN KEY (party_id) REFERENCES public.parties(id) ON DELETE RESTRICT;

--
-- Name: payments payments_sawmill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_sawmill_id_fkey FOREIGN KEY (sawmill_id) REFERENCES public.sawmills(id) ON DELETE RESTRICT;

--
-- Name: payments payments_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: profiles profiles_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.profiles
    ADD CONSTRAINT profiles_id_fkey FOREIGN KEY (id) REFERENCES auth.users(id) ON DELETE CASCADE;

--
-- Name: profiles profiles_mill_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.profiles
    ADD CONSTRAINT profiles_mill_unit_id_fkey FOREIGN KEY (mill_unit_id) REFERENCES public.mill_units(id) ON DELETE SET NULL;

--
-- Name: sawmill_contacts sawmill_contacts_sawmill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmill_contacts
    ADD CONSTRAINT sawmill_contacts_sawmill_id_fkey FOREIGN KEY (sawmill_id) REFERENCES public.sawmills(id) ON DELETE CASCADE;

--
-- Name: sawmill_contacts sawmill_contacts_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmill_contacts
    ADD CONSTRAINT sawmill_contacts_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: sawmill_rates sawmill_rates_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmill_rates
    ADD CONSTRAINT sawmill_rates_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: sawmill_rates sawmill_rates_sawmill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmill_rates
    ADD CONSTRAINT sawmill_rates_sawmill_id_fkey FOREIGN KEY (sawmill_id) REFERENCES public.sawmills(id) ON DELETE RESTRICT;

--
-- Name: sawmill_tax sawmill_tax_sawmill_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmill_tax
    ADD CONSTRAINT sawmill_tax_sawmill_id_fkey FOREIGN KEY (sawmill_id) REFERENCES public.sawmills(id) ON DELETE CASCADE;

--
-- Name: sawmill_tax sawmill_tax_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmill_tax
    ADD CONSTRAINT sawmill_tax_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: sawmills sawmills_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sawmills
    ADD CONSTRAINT sawmills_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: vehicle_runs vehicle_runs_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vehicle_runs
    ADD CONSTRAINT vehicle_runs_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: vehicle_runs vehicle_runs_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vehicle_runs
    ADD CONSTRAINT vehicle_runs_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: vehicle_runs vehicle_runs_vehicle_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vehicle_runs
    ADD CONSTRAINT vehicle_runs_vehicle_id_fkey FOREIGN KEY (vehicle_id) REFERENCES public.vehicles(id) ON DELETE RESTRICT;

--
-- Name: vehicles vehicles_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vehicles
    ADD CONSTRAINT vehicles_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: vehicles vehicles_keeper_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vehicles
    ADD CONSTRAINT vehicles_keeper_id_fkey FOREIGN KEY (keeper_id) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: vehicles vehicles_unit_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vehicles
    ADD CONSTRAINT vehicles_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES public.mill_units(id) ON DELETE SET NULL;

--
-- Name: vehicles vehicles_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vehicles
    ADD CONSTRAINT vehicles_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: weekly_targets weekly_targets_person_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.weekly_targets
    ADD CONSTRAINT weekly_targets_person_id_fkey FOREIGN KEY (person_id) REFERENCES public.profiles(id) ON DELETE CASCADE;

--
-- Name: weekly_targets weekly_targets_updated_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.weekly_targets
    ADD CONSTRAINT weekly_targets_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

--
-- Name: activity; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.activity ENABLE ROW LEVEL SECURITY;

--
-- Name: load_allocations add allocations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "add allocations" ON public.load_allocations FOR INSERT TO authenticated WITH CHECK ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_allocations.load_id)))));

--
-- Name: load_files add files; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "add files" ON public.load_files FOR INSERT TO authenticated WITH CHECK ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_files.load_id)))));

--
-- Name: load_lines add items; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "add items" ON public.load_lines FOR INSERT TO authenticated WITH CHECK ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_lines.load_id)))));

--
-- Name: loads add loads; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "add loads" ON public.loads FOR INSERT TO authenticated WITH CHECK ((( SELECT public.is_member() AS is_member) AND ((truck_stage <> ALL (ARRAY['planning'::text, 'truck_fixed'::text])) OR ( SELECT public.has_perm('plan'::text) AS has_perm))));

--
-- Name: load_tallies add tallies; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "add tallies" ON public.load_tallies FOR INSERT TO authenticated WITH CHECK ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_tallies.load_id)))));

--
-- Name: mill_expenses allowed people add mill expenses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "allowed people add mill expenses" ON public.mill_expenses FOR INSERT TO authenticated WITH CHECK ((( SELECT public.v2_office() AS v2_office) OR ((kind = 'mill'::text) AND ( SELECT public.has_perm('mill'::text) AS has_perm)) OR ((kind = ANY (ARRAY['driver'::text, 'repair'::text, 'vehicle'::text])) AND public.v2_keeper(vehicle_id))));

--
-- Name: app_settings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.app_settings ENABLE ROW LEVEL SECURITY;

--
-- Name: attendance; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.attendance ENABLE ROW LEVEL SECURITY;

--
-- Name: attendance_history; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.attendance_history ENABLE ROW LEVEL SECURITY;

--
-- Name: day_visits; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.day_visits ENABLE ROW LEVEL SECURITY;

--
-- Name: load_allocations delete allocations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "delete allocations" ON public.load_allocations FOR DELETE TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_allocations.load_id)))));

--
-- Name: load_lines delete items; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "delete items" ON public.load_lines FOR DELETE TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_lines.load_id)))));

--
-- Name: load_tallies delete tallies; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "delete tallies" ON public.load_tallies FOR DELETE TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_tallies.load_id)))));

--
-- Name: load_allocations edit allocations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "edit allocations" ON public.load_allocations FOR UPDATE TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_allocations.load_id))))) WITH CHECK (( SELECT public.is_member() AS is_member));

--
-- Name: load_lines edit items; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "edit items" ON public.load_lines FOR UPDATE TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_lines.load_id))))) WITH CHECK (( SELECT public.is_member() AS is_member));

--
-- Name: load_tallies edit tallies; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "edit tallies" ON public.load_tallies FOR UPDATE TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_tallies.load_id))))) WITH CHECK (( SELECT public.is_member() AS is_member));

--
-- Name: loads edit visible loads; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "edit visible loads" ON public.loads FOR UPDATE TO authenticated USING ((( SELECT public.is_member() AS is_member) AND ((truck_stage <> ALL (ARRAY['planning'::text, 'truck_fixed'::text])) OR ( SELECT public.has_perm('plan'::text) AS has_perm)))) WITH CHECK ((( SELECT public.is_member() AS is_member) AND ((truck_stage <> ALL (ARRAY['planning'::text, 'truck_fixed'::text])) OR ( SELECT public.has_perm('plan'::text) AS has_perm))));

--
-- Name: expense_categories expense people add categories; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "expense people add categories" ON public.expense_categories FOR INSERT TO authenticated WITH CHECK (( SELECT public.has_perm('expenses'::text) AS has_perm));

--
-- Name: load_costs expense people add expenses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "expense people add expenses" ON public.load_costs FOR INSERT TO authenticated WITH CHECK (( SELECT public.has_perm('expenses'::text) AS has_perm));

--
-- Name: load_costs expense people delete expenses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "expense people delete expenses" ON public.load_costs FOR DELETE TO authenticated USING (( SELECT public.has_perm('expenses'::text) AS has_perm));

--
-- Name: load_costs expense people edit expenses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "expense people edit expenses" ON public.load_costs FOR UPDATE TO authenticated USING (( SELECT public.has_perm('expenses'::text) AS has_perm)) WITH CHECK (( SELECT public.has_perm('expenses'::text) AS has_perm));

--
-- Name: expense_categories; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.expense_categories ENABLE ROW LEVEL SECURITY;

--
-- Name: load_billing finance all billing; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "finance all billing" ON public.load_billing TO authenticated USING (( SELECT public.has_perm('finance'::text) AS has_perm)) WITH CHECK (( SELECT public.has_perm('finance'::text) AS has_perm));

--
-- Name: payments finance all payments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "finance all payments" ON public.payments TO authenticated USING (( SELECT public.has_perm('finance'::text) AS has_perm)) WITH CHECK (( SELECT public.has_perm('finance'::text) AS has_perm));

--
-- Name: line_prices finance reads item rates; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "finance reads item rates" ON public.line_prices FOR SELECT TO authenticated USING ((( SELECT public.has_perm('finance'::text) AS has_perm) OR ( SELECT public.has_perm('rates'::text) AS has_perm)));

--
-- Name: sawmill_rates finance reads rate cards; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "finance reads rate cards" ON public.sawmill_rates FOR SELECT TO authenticated USING ((( SELECT public.has_perm('finance'::text) AS has_perm) OR ( SELECT public.has_perm('rates'::text) AS has_perm)));

--
-- Name: sawmill_tax finance reads sawmill GST; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "finance reads sawmill GST" ON public.sawmill_tax FOR SELECT TO authenticated USING ((( SELECT public.has_perm('finance'::text) AS has_perm) OR ( SELECT public.has_perm('rates'::text) AS has_perm)));

--
-- Name: holidays; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.holidays ENABLE ROW LEVEL SECURITY;

--
-- Name: line_prices; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.line_prices ENABLE ROW LEVEL SECURITY;

--
-- Name: load_allocations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.load_allocations ENABLE ROW LEVEL SECURITY;

--
-- Name: load_billing; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.load_billing ENABLE ROW LEVEL SECURITY;

--
-- Name: load_costs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.load_costs ENABLE ROW LEVEL SECURITY;

--
-- Name: load_files; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.load_files ENABLE ROW LEVEL SECURITY;

--
-- Name: load_lines; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.load_lines ENABLE ROW LEVEL SECURITY;

--
-- Name: load_reviews; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.load_reviews ENABLE ROW LEVEL SECURITY;

--
-- Name: load_tallies; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.load_tallies ENABLE ROW LEVEL SECURITY;

--
-- Name: loads; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.loads ENABLE ROW LEVEL SECURITY;

--
-- Name: sawmills members add sawmills; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "members add sawmills" ON public.sawmills FOR INSERT TO authenticated WITH CHECK (( SELECT public.is_member() AS is_member));

--
-- Name: holidays members read holidays; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "members read holidays" ON public.holidays FOR SELECT TO authenticated USING (( SELECT public.is_member() AS is_member));

--
-- Name: sawmills members read sawmills; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "members read sawmills" ON public.sawmills FOR SELECT TO authenticated USING (( SELECT public.is_member() AS is_member));

--
-- Name: app_settings members read settings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "members read settings" ON public.app_settings FOR SELECT TO authenticated USING (( SELECT public.is_member() AS is_member));

--
-- Name: wood_types members read wood types; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "members read wood types" ON public.wood_types FOR SELECT TO authenticated USING (( SELECT public.is_member() AS is_member));

--
-- Name: mill_attendance; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_attendance ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_cash; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_cash ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_days; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_days ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_expenses; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_expenses ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_history; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_history ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_incoming; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_incoming ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_labour; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_labour ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_outgoing; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_outgoing ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_production; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_production ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_stock; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_stock ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_suppliers; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_suppliers ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_units; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_units ENABLE ROW LEVEL SECURITY;

--
-- Name: mill_workers; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mill_workers ENABLE ROW LEVEL SECURITY;

--
-- Name: expense_categories money people read categories; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "money people read categories" ON public.expense_categories FOR SELECT TO authenticated USING ((( SELECT public.has_perm('expenses'::text) AS has_perm) OR ( SELECT public.has_perm('finance'::text) AS has_perm)));

--
-- Name: load_costs money people read expenses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "money people read expenses" ON public.load_costs FOR SELECT TO authenticated USING ((( SELECT public.has_perm('expenses'::text) AS has_perm) OR ( SELECT public.has_perm('finance'::text) AS has_perm)));

--
-- Name: load_reviews my checks: add; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "my checks: add" ON public.load_reviews FOR INSERT TO authenticated WITH CHECK (((user_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)));

--
-- Name: load_reviews my checks: read; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "my checks: read" ON public.load_reviews FOR SELECT TO authenticated USING ((user_id = ( SELECT auth.uid() AS uid)));

--
-- Name: load_reviews my checks: update; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "my checks: update" ON public.load_reviews FOR UPDATE TO authenticated USING ((user_id = ( SELECT auth.uid() AS uid))) WITH CHECK ((user_id = ( SELECT auth.uid() AS uid)));

--
-- Name: sawmill_contacts office adds mill contacts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office adds mill contacts" ON public.sawmill_contacts FOR INSERT TO authenticated WITH CHECK (( SELECT public.v2_office() AS v2_office));

--
-- Name: parties office adds parties; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office adds parties" ON public.parties FOR INSERT TO authenticated WITH CHECK (( SELECT public.v2_office() AS v2_office));

--
-- Name: sawmill_contacts office deletes mill contacts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office deletes mill contacts" ON public.sawmill_contacts FOR DELETE TO authenticated USING (( SELECT public.v2_office() AS v2_office));

--
-- Name: sawmill_contacts office edits mill contacts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office edits mill contacts" ON public.sawmill_contacts FOR UPDATE TO authenticated USING (( SELECT public.v2_office() AS v2_office)) WITH CHECK (( SELECT public.v2_office() AS v2_office));

--
-- Name: parties office edits parties; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office edits parties" ON public.parties FOR UPDATE TO authenticated USING (( SELECT public.v2_office() AS v2_office)) WITH CHECK (( SELECT public.v2_office() AS v2_office));

--
-- Name: sawmills office edits sawmills; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office edits sawmills" ON public.sawmills FOR UPDATE TO authenticated USING (( SELECT public.v2_office() AS v2_office)) WITH CHECK (( SELECT public.v2_office() AS v2_office));

--
-- Name: vehicle_runs office or keeper reads trips; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office or keeper reads trips" ON public.vehicle_runs FOR SELECT TO authenticated USING ((( SELECT public.v2_office() AS v2_office) OR public.v2_keeper(vehicle_id)));

--
-- Name: vehicles office or keeper reads vehicles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office or keeper reads vehicles" ON public.vehicles FOR SELECT TO authenticated USING ((( SELECT public.v2_office() AS v2_office) OR ((keeper_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member))));

--
-- Name: mill_expenses office or own reads mill expenses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office or own reads mill expenses" ON public.mill_expenses FOR SELECT TO authenticated USING ((( SELECT public.v2_office() AS v2_office) OR ((created_by = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member))));

--
-- Name: sawmill_contacts office reads mill contacts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office reads mill contacts" ON public.sawmill_contacts FOR SELECT TO authenticated USING (( SELECT public.v2_office() AS v2_office));

--
-- Name: parties office reads parties; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "office reads parties" ON public.parties FOR SELECT TO authenticated USING (( SELECT public.v2_office() AS v2_office));

--
-- Name: attendance own or owner adds attendance; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "own or owner adds attendance" ON public.attendance FOR INSERT TO authenticated WITH CHECK ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner)));

--
-- Name: day_visits own or owner adds visits; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "own or owner adds visits" ON public.day_visits FOR INSERT TO authenticated WITH CHECK ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner)));

--
-- Name: attendance own or owner edits attendance; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "own or owner edits attendance" ON public.attendance FOR UPDATE TO authenticated USING ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner))) WITH CHECK ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner)));

--
-- Name: day_visits own or owner edits visits; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "own or owner edits visits" ON public.day_visits FOR UPDATE TO authenticated USING ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner))) WITH CHECK ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner)));

--
-- Name: attendance own or owner reads attendance; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "own or owner reads attendance" ON public.attendance FOR SELECT TO authenticated USING ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner)));

--
-- Name: weekly_targets own or owner reads targets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "own or owner reads targets" ON public.weekly_targets FOR SELECT TO authenticated USING ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner)));

--
-- Name: day_visits own or owner reads visits; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "own or owner reads visits" ON public.day_visits FOR SELECT TO authenticated USING ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner)));

--
-- Name: attendance own or owner removes attendance; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "own or owner removes attendance" ON public.attendance FOR DELETE TO authenticated USING ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner)));

--
-- Name: day_visits own or owner removes visits; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "own or owner removes visits" ON public.day_visits FOR DELETE TO authenticated USING ((((person_id = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)) OR ( SELECT public.is_owner() AS is_owner)));

--
-- Name: holidays owner adds holidays; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner adds holidays" ON public.holidays FOR INSERT TO authenticated WITH CHECK (( SELECT public.is_owner() AS is_owner));

--
-- Name: mill_units owner adds mill units; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner adds mill units" ON public.mill_units FOR INSERT TO authenticated WITH CHECK (( SELECT public.is_owner() AS is_owner));

--
-- Name: weekly_targets owner adds targets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner adds targets" ON public.weekly_targets FOR INSERT TO authenticated WITH CHECK (( SELECT public.is_owner() AS is_owner));

--
-- Name: vehicles owner adds vehicles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner adds vehicles" ON public.vehicles FOR INSERT TO authenticated WITH CHECK (( SELECT public.is_owner() AS is_owner));

--
-- Name: mill_stock owner and accountant add mill stock; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner and accountant add mill stock" ON public.mill_stock FOR INSERT TO authenticated WITH CHECK ((( SELECT public.is_owner() AS is_owner) OR ( SELECT public.has_perm('finance'::text) AS has_perm)));

--
-- Name: mill_stock owner and accountant change mill stock; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner and accountant change mill stock" ON public.mill_stock FOR UPDATE TO authenticated USING ((( SELECT public.is_owner() AS is_owner) OR ( SELECT public.has_perm('finance'::text) AS has_perm))) WITH CHECK ((( SELECT public.is_owner() AS is_owner) OR ( SELECT public.has_perm('finance'::text) AS has_perm)));

--
-- Name: mill_stock owner and accountant read mill stock; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner and accountant read mill stock" ON public.mill_stock FOR SELECT TO authenticated USING ((( SELECT public.is_owner() AS is_owner) OR ( SELECT public.has_perm('finance'::text) AS has_perm)));

--
-- Name: mill_stock owner and accountant remove mill stock; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner and accountant remove mill stock" ON public.mill_stock FOR DELETE TO authenticated USING ((( SELECT public.is_owner() AS is_owner) OR ( SELECT public.has_perm('finance'::text) AS has_perm)));

--
-- Name: loads owner deletes loads; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner deletes loads" ON public.loads FOR DELETE TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: parties owner deletes parties v2; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner deletes parties v2" ON public.parties FOR DELETE TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: sawmills owner deletes sawmills v2; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner deletes sawmills v2" ON public.sawmills FOR DELETE TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: holidays owner edits holidays; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner edits holidays" ON public.holidays FOR UPDATE TO authenticated USING (( SELECT public.is_owner() AS is_owner)) WITH CHECK (( SELECT public.is_owner() AS is_owner));

--
-- Name: mill_units owner edits mill units; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner edits mill units" ON public.mill_units FOR UPDATE TO authenticated USING (( SELECT public.is_owner() AS is_owner)) WITH CHECK (( SELECT public.is_owner() AS is_owner));

--
-- Name: weekly_targets owner edits targets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner edits targets" ON public.weekly_targets FOR UPDATE TO authenticated USING (( SELECT public.is_owner() AS is_owner)) WITH CHECK (( SELECT public.is_owner() AS is_owner));

--
-- Name: vehicles owner edits vehicles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner edits vehicles" ON public.vehicles FOR UPDATE TO authenticated USING (( SELECT public.is_owner() AS is_owner)) WITH CHECK (( SELECT public.is_owner() AS is_owner));

--
-- Name: vehicle_runs owner or keeper adds trips; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or keeper adds trips" ON public.vehicle_runs FOR INSERT TO authenticated WITH CHECK ((( SELECT public.is_owner() AS is_owner) OR public.v2_keeper(vehicle_id)));

--
-- Name: vehicle_runs owner or keeper edits trips; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or keeper edits trips" ON public.vehicle_runs FOR UPDATE TO authenticated USING ((( SELECT public.is_owner() AS is_owner) OR public.v2_keeper(vehicle_id))) WITH CHECK ((( SELECT public.is_owner() AS is_owner) OR public.v2_keeper(vehicle_id)));

--
-- Name: vehicle_runs owner or keeper removes trips; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or keeper removes trips" ON public.vehicle_runs FOR DELETE TO authenticated USING ((( SELECT public.is_owner() AS is_owner) OR public.v2_keeper(vehicle_id)));

--
-- Name: mill_expenses owner or own edits mill expenses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or own edits mill expenses" ON public.mill_expenses FOR UPDATE TO authenticated USING ((( SELECT public.is_owner() AS is_owner) OR ((created_by = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member)))) WITH CHECK ((( SELECT public.is_owner() AS is_owner) OR ((created_by = ( SELECT auth.uid() AS uid)) AND (( SELECT public.v2_office() AS v2_office) OR ((kind = 'mill'::text) AND ( SELECT public.has_perm('mill'::text) AS has_perm)) OR ((kind = ANY (ARRAY['driver'::text, 'repair'::text, 'vehicle'::text])) AND public.v2_keeper(vehicle_id))))));

--
-- Name: mill_expenses owner or own removes mill expenses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or own removes mill expenses" ON public.mill_expenses FOR DELETE TO authenticated USING ((( SELECT public.is_owner() AS is_owner) OR ((created_by = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member))));

--
-- Name: mill_cash owner or the writer removes mill_cash; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or the writer removes mill_cash" ON public.mill_cash FOR DELETE TO authenticated USING ((public.v2_mill_book(unit_id) AND (( SELECT public.is_owner() AS is_owner) OR (created_by = ( SELECT auth.uid() AS uid)))));

--
-- Name: mill_days owner or the writer removes mill_days; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or the writer removes mill_days" ON public.mill_days FOR DELETE TO authenticated USING ((public.v2_mill_book(unit_id) AND (( SELECT public.is_owner() AS is_owner) OR (created_by = ( SELECT auth.uid() AS uid)))));

--
-- Name: mill_incoming owner or the writer removes mill_incoming; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or the writer removes mill_incoming" ON public.mill_incoming FOR DELETE TO authenticated USING ((public.v2_mill_book(unit_id) AND (( SELECT public.is_owner() AS is_owner) OR (created_by = ( SELECT auth.uid() AS uid)))));

--
-- Name: mill_labour owner or the writer removes mill_labour; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or the writer removes mill_labour" ON public.mill_labour FOR DELETE TO authenticated USING ((public.v2_mill_book(unit_id) AND (( SELECT public.is_owner() AS is_owner) OR (created_by = ( SELECT auth.uid() AS uid)))));

--
-- Name: mill_outgoing owner or the writer removes mill_outgoing; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or the writer removes mill_outgoing" ON public.mill_outgoing FOR DELETE TO authenticated USING ((public.v2_mill_book(unit_id) AND (( SELECT public.is_owner() AS is_owner) OR (created_by = ( SELECT auth.uid() AS uid)))));

--
-- Name: mill_production owner or the writer removes mill_production; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner or the writer removes mill_production" ON public.mill_production FOR DELETE TO authenticated USING ((public.v2_mill_book(unit_id) AND (( SELECT public.is_owner() AS is_owner) OR (created_by = ( SELECT auth.uid() AS uid)))));

--
-- Name: attendance_history owner reads attendance history; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner reads attendance history" ON public.attendance_history FOR SELECT TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: mill_history owner reads mill history; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner reads mill history" ON public.mill_history FOR SELECT TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: holidays owner removes holidays; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner removes holidays" ON public.holidays FOR DELETE TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: mill_suppliers owner removes mill suppliers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner removes mill suppliers" ON public.mill_suppliers FOR DELETE TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: mill_units owner removes mill units; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner removes mill units" ON public.mill_units FOR DELETE TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: weekly_targets owner removes targets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner removes targets" ON public.weekly_targets FOR DELETE TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: vehicles owner removes vehicles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner removes vehicles" ON public.vehicles FOR DELETE TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: mill_workers owner removes workers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner removes workers" ON public.mill_workers FOR DELETE TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: mill_units owner, office or its people read a mill; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owner, office or its people read a mill" ON public.mill_units FOR SELECT TO authenticated USING ((( SELECT public.is_owner() AS is_owner) OR ( SELECT public.v2_office() AS v2_office) OR (id = ( SELECT public.v2_my_unit() AS v2_my_unit))));

--
-- Name: password_resets owners read password requests; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "owners read password requests" ON public.password_resets FOR SELECT TO authenticated USING (( SELECT public.is_owner() AS is_owner));

--
-- Name: parties; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.parties ENABLE ROW LEVEL SECURITY;

--
-- Name: password_resets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.password_resets ENABLE ROW LEVEL SECURITY;

--
-- Name: payments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.payments ENABLE ROW LEVEL SECURITY;

--
-- Name: app_settings people managers add settings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "people managers add settings" ON public.app_settings FOR INSERT TO authenticated WITH CHECK (( SELECT public.has_perm('people'::text) AS has_perm));

--
-- Name: app_settings people managers change settings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "people managers change settings" ON public.app_settings FOR UPDATE TO authenticated USING (( SELECT public.has_perm('people'::text) AS has_perm)) WITH CHECK (( SELECT public.has_perm('people'::text) AS has_perm));

--
-- Name: profiles people managers manage people; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "people managers manage people" ON public.profiles FOR UPDATE TO authenticated USING (( SELECT public.has_perm('people'::text) AS has_perm)) WITH CHECK (( SELECT public.has_perm('people'::text) AS has_perm));

--
-- Name: wood_types planners add wood types; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "planners add wood types" ON public.wood_types FOR INSERT TO authenticated WITH CHECK (( SELECT public.has_perm('plan'::text) AS has_perm));

--
-- Name: wood_types planners edit wood types; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "planners edit wood types" ON public.wood_types FOR UPDATE TO authenticated USING (( SELECT public.has_perm('plan'::text) AS has_perm)) WITH CHECK (( SELECT public.has_perm('plan'::text) AS has_perm));

--
-- Name: profiles; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;

--
-- Name: line_prices rates people add item rates; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "rates people add item rates" ON public.line_prices FOR INSERT TO authenticated WITH CHECK (( SELECT public.has_perm('rates'::text) AS has_perm));

--
-- Name: sawmill_rates rates people add rate cards; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "rates people add rate cards" ON public.sawmill_rates FOR INSERT TO authenticated WITH CHECK (( SELECT public.has_perm('rates'::text) AS has_perm));

--
-- Name: sawmill_tax rates people change sawmill GST; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "rates people change sawmill GST" ON public.sawmill_tax FOR UPDATE TO authenticated USING (( SELECT public.has_perm('rates'::text) AS has_perm)) WITH CHECK (( SELECT public.has_perm('rates'::text) AS has_perm));

--
-- Name: sawmill_tax rates people clear sawmill GST; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "rates people clear sawmill GST" ON public.sawmill_tax FOR DELETE TO authenticated USING (( SELECT public.has_perm('rates'::text) AS has_perm));

--
-- Name: line_prices rates people edit item rates; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "rates people edit item rates" ON public.line_prices FOR UPDATE TO authenticated USING (( SELECT public.has_perm('rates'::text) AS has_perm)) WITH CHECK (( SELECT public.has_perm('rates'::text) AS has_perm));

--
-- Name: line_prices rates people remove item rates; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "rates people remove item rates" ON public.line_prices FOR DELETE TO authenticated USING (( SELECT public.has_perm('rates'::text) AS has_perm));

--
-- Name: sawmill_tax rates people set sawmill GST; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "rates people set sawmill GST" ON public.sawmill_tax FOR INSERT TO authenticated WITH CHECK (( SELECT public.has_perm('rates'::text) AS has_perm));

--
-- Name: activity read activity; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "read activity" ON public.activity FOR SELECT TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (( SELECT public.has_perm('finance'::text) AS has_perm) OR ( SELECT public.has_perm('expenses'::text) AS has_perm)) AND ((COALESCE(truck_stage, ''::text) <> ALL (ARRAY['planning'::text, 'truck_fixed'::text])) OR ( SELECT public.has_perm('plan'::text) AS has_perm)) AND ((visibility = 'all'::text) OR ((visibility = 'finance'::text) AND ( SELECT public.has_perm('finance'::text) AS has_perm)) OR ((visibility = 'expenses'::text) AND (( SELECT public.has_perm('expenses'::text) AS has_perm) OR ( SELECT public.has_perm('finance'::text) AS has_perm))))));

--
-- Name: load_allocations read allocations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "read allocations" ON public.load_allocations FOR SELECT TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_allocations.load_id)))));

--
-- Name: load_files read files; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "read files" ON public.load_files FOR SELECT TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_files.load_id))) AND ((kind <> 'Final weigh slip'::text) OR ( SELECT public.has_perm('finance'::text) AS has_perm))));

--
-- Name: load_lines read items; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "read items" ON public.load_lines FOR SELECT TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_lines.load_id)))));

--
-- Name: load_tallies read tallies; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "read tallies" ON public.load_tallies FOR SELECT TO authenticated USING ((( SELECT public.is_member() AS is_member) AND (EXISTS ( SELECT 1
   FROM public.loads l
  WHERE (l.id = load_tallies.load_id)))));

--
-- Name: loads read visible loads; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "read visible loads" ON public.loads FOR SELECT TO authenticated USING ((( SELECT public.is_member() AS is_member) AND ((truck_stage <> ALL (ARRAY['planning'::text, 'truck_fixed'::text])) OR ( SELECT public.has_perm('plan'::text) AS has_perm))));

--
-- Name: load_files remove own files or owner; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "remove own files or owner" ON public.load_files FOR DELETE TO authenticated USING ((( SELECT public.is_owner() AS is_owner) OR ((created_by = ( SELECT auth.uid() AS uid)) AND ( SELECT public.is_member() AS is_member))));

--
-- Name: sawmill_contacts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.sawmill_contacts ENABLE ROW LEVEL SECURITY;

--
-- Name: sawmill_rates; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.sawmill_rates ENABLE ROW LEVEL SECURITY;

--
-- Name: sawmill_tax; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.sawmill_tax ENABLE ROW LEVEL SECURITY;

--
-- Name: sawmills; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.sawmills ENABLE ROW LEVEL SECURITY;

--
-- Name: profiles see own or same-side profiles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "see own or same-side profiles" ON public.profiles FOR SELECT TO authenticated USING (((id = ( SELECT auth.uid() AS uid)) OR public.v2_sees_profile(role, mill_unit_id)));

--
-- Name: mill_workers sheet keepers of the mill add workers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "sheet keepers of the mill add workers" ON public.mill_workers FOR INSERT TO authenticated WITH CHECK ((( SELECT public.has_perm('mill_att'::text) AS has_perm) AND public.v2_mill_book(unit_id)));

--
-- Name: mill_attendance sheet keepers of the mill change attendance; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "sheet keepers of the mill change attendance" ON public.mill_attendance FOR UPDATE TO authenticated USING ((( SELECT public.has_perm('mill_att'::text) AS has_perm) AND public.v2_mill_book(public.v2_worker_unit(worker_id)))) WITH CHECK ((( SELECT public.has_perm('mill_att'::text) AS has_perm) AND public.v2_mill_book(public.v2_worker_unit(worker_id))));

--
-- Name: mill_attendance sheet keepers of the mill clear attendance; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "sheet keepers of the mill clear attendance" ON public.mill_attendance FOR DELETE TO authenticated USING ((( SELECT public.has_perm('mill_att'::text) AS has_perm) AND public.v2_mill_book(public.v2_worker_unit(worker_id))));

--
-- Name: mill_workers sheet keepers of the mill edit workers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "sheet keepers of the mill edit workers" ON public.mill_workers FOR UPDATE TO authenticated USING ((( SELECT public.has_perm('mill_att'::text) AS has_perm) AND public.v2_mill_book(unit_id))) WITH CHECK ((( SELECT public.has_perm('mill_att'::text) AS has_perm) AND public.v2_mill_book(unit_id)));

--
-- Name: mill_attendance sheet keepers of the mill mark attendance; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "sheet keepers of the mill mark attendance" ON public.mill_attendance FOR INSERT TO authenticated WITH CHECK ((( SELECT public.has_perm('mill_att'::text) AS has_perm) AND public.v2_mill_book(public.v2_worker_unit(worker_id))));

--
-- Name: mill_attendance sheet keepers of the mill read attendance; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "sheet keepers of the mill read attendance" ON public.mill_attendance FOR SELECT TO authenticated USING ((( SELECT public.has_perm('mill_att'::text) AS has_perm) AND public.v2_mill_book(public.v2_worker_unit(worker_id))));

--
-- Name: mill_workers sheet keepers of the mill read workers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "sheet keepers of the mill read workers" ON public.mill_workers FOR SELECT TO authenticated USING ((( SELECT public.has_perm('mill_att'::text) AS has_perm) AND public.v2_mill_book(unit_id)));

--
-- Name: mill_cash the mill's people add mill_cash; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people add mill_cash" ON public.mill_cash FOR INSERT TO authenticated WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_days the mill's people add mill_days; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people add mill_days" ON public.mill_days FOR INSERT TO authenticated WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_incoming the mill's people add mill_incoming; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people add mill_incoming" ON public.mill_incoming FOR INSERT TO authenticated WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_labour the mill's people add mill_labour; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people add mill_labour" ON public.mill_labour FOR INSERT TO authenticated WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_outgoing the mill's people add mill_outgoing; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people add mill_outgoing" ON public.mill_outgoing FOR INSERT TO authenticated WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_production the mill's people add mill_production; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people add mill_production" ON public.mill_production FOR INSERT TO authenticated WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_suppliers the mill's people add mill_suppliers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people add mill_suppliers" ON public.mill_suppliers FOR INSERT TO authenticated WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_cash the mill's people change mill_cash; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people change mill_cash" ON public.mill_cash FOR UPDATE TO authenticated USING (public.v2_mill_book(unit_id)) WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_days the mill's people change mill_days; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people change mill_days" ON public.mill_days FOR UPDATE TO authenticated USING (public.v2_mill_book(unit_id)) WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_incoming the mill's people change mill_incoming; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people change mill_incoming" ON public.mill_incoming FOR UPDATE TO authenticated USING (public.v2_mill_book(unit_id)) WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_labour the mill's people change mill_labour; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people change mill_labour" ON public.mill_labour FOR UPDATE TO authenticated USING (public.v2_mill_book(unit_id)) WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_outgoing the mill's people change mill_outgoing; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people change mill_outgoing" ON public.mill_outgoing FOR UPDATE TO authenticated USING (public.v2_mill_book(unit_id)) WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_production the mill's people change mill_production; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people change mill_production" ON public.mill_production FOR UPDATE TO authenticated USING (public.v2_mill_book(unit_id)) WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_suppliers the mill's people change mill_suppliers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people change mill_suppliers" ON public.mill_suppliers FOR UPDATE TO authenticated USING (public.v2_mill_book(unit_id)) WITH CHECK (public.v2_mill_book(unit_id));

--
-- Name: mill_cash the mill's people read mill_cash; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people read mill_cash" ON public.mill_cash FOR SELECT TO authenticated USING (public.v2_mill_book(unit_id));

--
-- Name: mill_days the mill's people read mill_days; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people read mill_days" ON public.mill_days FOR SELECT TO authenticated USING (public.v2_mill_book(unit_id));

--
-- Name: mill_incoming the mill's people read mill_incoming; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people read mill_incoming" ON public.mill_incoming FOR SELECT TO authenticated USING (public.v2_mill_book(unit_id));

--
-- Name: mill_labour the mill's people read mill_labour; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people read mill_labour" ON public.mill_labour FOR SELECT TO authenticated USING (public.v2_mill_book(unit_id));

--
-- Name: mill_outgoing the mill's people read mill_outgoing; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people read mill_outgoing" ON public.mill_outgoing FOR SELECT TO authenticated USING (public.v2_mill_book(unit_id));

--
-- Name: mill_production the mill's people read mill_production; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people read mill_production" ON public.mill_production FOR SELECT TO authenticated USING (public.v2_mill_book(unit_id));

--
-- Name: mill_suppliers the mill's people read mill_suppliers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY "the mill's people read mill_suppliers" ON public.mill_suppliers FOR SELECT TO authenticated USING (public.v2_mill_book(unit_id));

--
-- Name: vehicle_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.vehicle_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: vehicles; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.vehicles ENABLE ROW LEVEL SECURITY;

--
-- Name: weekly_targets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.weekly_targets ENABLE ROW LEVEL SECURITY;

--
-- Name: wood_types; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.wood_types ENABLE ROW LEVEL SECURITY;

--
-- Name: SCHEMA public; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA public TO anon;
GRANT USAGE ON SCHEMA public TO authenticated;
GRANT USAGE ON SCHEMA public TO service_role;

--
-- Name: FUNCTION approve_password_reset(p_id bigint); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.approve_password_reset(p_id bigint) FROM PUBLIC;
GRANT ALL ON FUNCTION public.approve_password_reset(p_id bigint) TO authenticated;
GRANT ALL ON FUNCTION public.approve_password_reset(p_id bigint) TO service_role;

--
-- Name: FUNCTION cancel_password_reset(p_id bigint); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.cancel_password_reset(p_id bigint) FROM PUBLIC;
GRANT ALL ON FUNCTION public.cancel_password_reset(p_id bigint) TO authenticated;
GRANT ALL ON FUNCTION public.cancel_password_reset(p_id bigint) TO service_role;

--
-- Name: FUNCTION handle_new_user(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.handle_new_user() FROM PUBLIC;
GRANT ALL ON FUNCTION public.handle_new_user() TO service_role;

--
-- Name: FUNCTION has_perm(p text); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.has_perm(p text) FROM PUBLIC;
GRANT ALL ON FUNCTION public.has_perm(p text) TO authenticated;
GRANT ALL ON FUNCTION public.has_perm(p text) TO service_role;

--
-- Name: FUNCTION is_admin(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.is_admin() FROM PUBLIC;
GRANT ALL ON FUNCTION public.is_admin() TO authenticated;
GRANT ALL ON FUNCTION public.is_admin() TO service_role;

--
-- Name: FUNCTION is_member(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.is_member() FROM PUBLIC;
GRANT ALL ON FUNCTION public.is_member() TO authenticated;
GRANT ALL ON FUNCTION public.is_member() TO service_role;

--
-- Name: FUNCTION is_owner(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.is_owner() FROM PUBLIC;
GRANT ALL ON FUNCTION public.is_owner() TO authenticated;
GRANT ALL ON FUNCTION public.is_owner() TO service_role;

--
-- Name: FUNCTION jsonb_diff(o jsonb, n jsonb, skip text[]); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.jsonb_diff(o jsonb, n jsonb, skip text[]) FROM PUBLIC;
GRANT ALL ON FUNCTION public.jsonb_diff(o jsonb, n jsonb, skip text[]) TO authenticated;
GRANT ALL ON FUNCTION public.jsonb_diff(o jsonb, n jsonb, skip text[]) TO service_role;

--
-- Name: FUNCTION password_reset_redeem(p_login text, p_code text); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.password_reset_redeem(p_login text, p_code text) FROM PUBLIC;
GRANT ALL ON FUNCTION public.password_reset_redeem(p_login text, p_code text) TO service_role;

--
-- Name: FUNCTION request_password_reset(p_login text); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.request_password_reset(p_login text) FROM PUBLIC;
GRANT ALL ON FUNCTION public.request_password_reset(p_login text) TO anon;
GRANT ALL ON FUNCTION public.request_password_reset(p_login text) TO authenticated;
GRANT ALL ON FUNCTION public.request_password_reset(p_login text) TO service_role;

--
-- Name: FUNCTION size_grade_for(len numeric); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.size_grade_for(len numeric) FROM PUBLIC;
GRANT ALL ON FUNCTION public.size_grade_for(len numeric) TO authenticated;
GRANT ALL ON FUNCTION public.size_grade_for(len numeric) TO service_role;

--
-- Name: FUNCTION v2_alloc_rules(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_alloc_rules() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_alloc_rules() TO service_role;

--
-- Name: FUNCTION v2_bill_gst(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_bill_gst() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_bill_gst() TO service_role;

--
-- Name: FUNCTION v2_contact_stamp(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_contact_stamp() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_contact_stamp() TO service_role;

--
-- Name: FUNCTION v2_day_history(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_day_history() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_day_history() TO service_role;

--
-- Name: FUNCTION v2_day_rules(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_day_rules() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_day_rules() TO service_role;

--
-- Name: FUNCTION v2_expense_rules(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_expense_rules() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_expense_rules() TO service_role;

--
-- Name: FUNCTION v2_file_rules(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_file_rules() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_file_rules() TO service_role;

--
-- Name: FUNCTION v2_has_driver_photo(p_load bigint); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_has_driver_photo(p_load bigint) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_has_driver_photo(p_load bigint) TO authenticated;
GRANT ALL ON FUNCTION public.v2_has_driver_photo(p_load bigint) TO service_role;

--
-- Name: FUNCTION v2_is_major(p_entity text, p_action text, p_changes jsonb); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_is_major(p_entity text, p_action text, p_changes jsonb) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_is_major(p_entity text, p_action text, p_changes jsonb) TO authenticated;
GRANT ALL ON FUNCTION public.v2_is_major(p_entity text, p_action text, p_changes jsonb) TO service_role;

--
-- Name: FUNCTION v2_item_alloc(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_item_alloc() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_item_alloc() TO service_role;

--
-- Name: FUNCTION v2_keeper(p_vehicle bigint); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_keeper(p_vehicle bigint) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_keeper(p_vehicle bigint) TO authenticated;
GRANT ALL ON FUNCTION public.v2_keeper(p_vehicle bigint) TO service_role;

--
-- Name: FUNCTION v2_line_rules(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_line_rules() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_line_rules() TO service_role;

--
-- Name: FUNCTION v2_log(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_log() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_log() TO service_role;

--
-- Name: FUNCTION v2_mark_checked(p_load_ids bigint[]); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_mark_checked(p_load_ids bigint[]) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_mark_checked(p_load_ids bigint[]) TO authenticated;
GRANT ALL ON FUNCTION public.v2_mark_checked(p_load_ids bigint[]) TO service_role;

--
-- Name: FUNCTION v2_mill_book(p_unit bigint); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_mill_book(p_unit bigint) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_mill_book(p_unit bigint) TO authenticated;
GRANT ALL ON FUNCTION public.v2_mill_book(p_unit bigint) TO service_role;

--
-- Name: FUNCTION v2_mill_day_check(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_mill_day_check() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_mill_day_check() TO service_role;

--
-- Name: FUNCTION v2_mill_day_open(p_unit bigint, p_day date); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_mill_day_open(p_unit bigint, p_day date) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_mill_day_open(p_unit bigint, p_day date) TO authenticated;
GRANT ALL ON FUNCTION public.v2_mill_day_open(p_unit bigint, p_day date) TO service_role;

--
-- Name: FUNCTION v2_mill_history(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_mill_history() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_mill_history() TO service_role;

--
-- Name: FUNCTION v2_mill_role_perms(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_mill_role_perms() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_mill_role_perms() TO service_role;

--
-- Name: FUNCTION v2_mill_rules(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_mill_rules() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_mill_rules() TO service_role;

--
-- Name: FUNCTION v2_mill_stamp(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_mill_stamp() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_mill_stamp() TO service_role;

--
-- Name: FUNCTION v2_mill_window(p_day date); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_mill_window(p_day date) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_mill_window(p_day date) TO authenticated;
GRANT ALL ON FUNCTION public.v2_mill_window(p_day date) TO service_role;

--
-- Name: FUNCTION v2_my_unit(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_my_unit() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_my_unit() TO authenticated;
GRANT ALL ON FUNCTION public.v2_my_unit() TO service_role;

--
-- Name: FUNCTION v2_office(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_office() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_office() TO authenticated;
GRANT ALL ON FUNCTION public.v2_office() TO service_role;

--
-- Name: FUNCTION v2_post_note(p_load bigint, p_message text, p_admin_only boolean); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean) TO authenticated;
GRANT ALL ON FUNCTION public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean) TO service_role;

--
-- Name: FUNCTION v2_profile_guard(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_profile_guard() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_profile_guard() TO service_role;

--
-- Name: FUNCTION v2_sees_profile(p_role text, p_unit bigint); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_sees_profile(p_role text, p_unit bigint) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_sees_profile(p_role text, p_unit bigint) TO authenticated;
GRANT ALL ON FUNCTION public.v2_sees_profile(p_role text, p_unit bigint) TO service_role;

--
-- Name: FUNCTION v2_setting(p_key text); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_setting(p_key text) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_setting(p_key text) TO authenticated;
GRANT ALL ON FUNCTION public.v2_setting(p_key text) TO service_role;

--
-- Name: FUNCTION v2_stage_rules(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_stage_rules() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_stage_rules() TO service_role;

--
-- Name: FUNCTION v2_stamp(); Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON FUNCTION public.v2_stamp() TO anon;
GRANT ALL ON FUNCTION public.v2_stamp() TO authenticated;
GRANT ALL ON FUNCTION public.v2_stamp() TO service_role;

--
-- Name: FUNCTION v2_tally_clean(p jsonb); Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON FUNCTION public.v2_tally_clean(p jsonb) TO anon;
GRANT ALL ON FUNCTION public.v2_tally_clean(p jsonb) TO authenticated;
GRANT ALL ON FUNCTION public.v2_tally_clean(p jsonb) TO service_role;

--
-- Name: FUNCTION v2_tally_items(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_tally_items() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_tally_items() TO service_role;

--
-- Name: FUNCTION v2_tally_rules(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_tally_rules() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_tally_rules() TO service_role;

--
-- Name: FUNCTION v2_tally_totals(p jsonb); Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON FUNCTION public.v2_tally_totals(p jsonb) TO anon;
GRANT ALL ON FUNCTION public.v2_tally_totals(p jsonb) TO authenticated;
GRANT ALL ON FUNCTION public.v2_tally_totals(p jsonb) TO service_role;

--
-- Name: FUNCTION v2_target_stamp(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_target_stamp() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_target_stamp() TO service_role;

--
-- Name: FUNCTION v2_today(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_today() FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_today() TO authenticated;
GRANT ALL ON FUNCTION public.v2_today() TO service_role;

--
-- Name: FUNCTION v2_touch(p_load bigint); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_touch(p_load bigint) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_touch(p_load bigint) TO service_role;

--
-- Name: FUNCTION v2_worker_unit(p_worker bigint); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.v2_worker_unit(p_worker bigint) FROM PUBLIC;
GRANT ALL ON FUNCTION public.v2_worker_unit(p_worker bigint) TO authenticated;
GRANT ALL ON FUNCTION public.v2_worker_unit(p_worker bigint) TO service_role;

--
-- Name: TABLE activity; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,REFERENCES,TRIGGER,TRUNCATE ON TABLE public.activity TO authenticated;
GRANT ALL ON TABLE public.activity TO service_role;

--
-- Name: SEQUENCE activity_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.activity_id_seq TO anon;
GRANT ALL ON SEQUENCE public.activity_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.activity_id_seq TO service_role;

--
-- Name: TABLE app_settings; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.app_settings TO authenticated;
GRANT ALL ON TABLE public.app_settings TO service_role;

--
-- Name: TABLE attendance; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.attendance TO authenticated;
GRANT ALL ON TABLE public.attendance TO service_role;

--
-- Name: TABLE attendance_history; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.attendance_history TO authenticated;
GRANT ALL ON TABLE public.attendance_history TO service_role;

--
-- Name: SEQUENCE attendance_history_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.attendance_history_id_seq TO service_role;

--
-- Name: SEQUENCE attendance_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.attendance_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.attendance_id_seq TO service_role;

--
-- Name: TABLE day_visits; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.day_visits TO authenticated;
GRANT ALL ON TABLE public.day_visits TO service_role;

--
-- Name: SEQUENCE day_visits_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.day_visits_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.day_visits_id_seq TO service_role;

--
-- Name: TABLE expense_categories; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.expense_categories TO authenticated;
GRANT ALL ON TABLE public.expense_categories TO service_role;

--
-- Name: TABLE holidays; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.holidays TO authenticated;
GRANT ALL ON TABLE public.holidays TO service_role;

--
-- Name: TABLE line_prices; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.line_prices TO authenticated;
GRANT ALL ON TABLE public.line_prices TO service_role;

--
-- Name: TABLE load_allocations; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.load_allocations TO authenticated;
GRANT ALL ON TABLE public.load_allocations TO service_role;

--
-- Name: SEQUENCE load_allocations_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.load_allocations_id_seq TO anon;
GRANT ALL ON SEQUENCE public.load_allocations_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.load_allocations_id_seq TO service_role;

--
-- Name: TABLE load_billing; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.load_billing TO authenticated;
GRANT ALL ON TABLE public.load_billing TO service_role;

--
-- Name: TABLE load_costs; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.load_costs TO authenticated;
GRANT ALL ON TABLE public.load_costs TO service_role;

--
-- Name: SEQUENCE load_costs_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.load_costs_id_seq TO anon;
GRANT ALL ON SEQUENCE public.load_costs_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.load_costs_id_seq TO service_role;

--
-- Name: TABLE load_files; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.load_files TO authenticated;
GRANT ALL ON TABLE public.load_files TO service_role;

--
-- Name: SEQUENCE load_files_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.load_files_id_seq TO anon;
GRANT ALL ON SEQUENCE public.load_files_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.load_files_id_seq TO service_role;

--
-- Name: TABLE load_lines; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.load_lines TO authenticated;
GRANT ALL ON TABLE public.load_lines TO service_role;

--
-- Name: SEQUENCE load_lines_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.load_lines_id_seq TO anon;
GRANT ALL ON SEQUENCE public.load_lines_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.load_lines_id_seq TO service_role;

--
-- Name: SEQUENCE load_no_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.load_no_seq TO anon;
GRANT ALL ON SEQUENCE public.load_no_seq TO authenticated;
GRANT ALL ON SEQUENCE public.load_no_seq TO service_role;

--
-- Name: TABLE load_reviews; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.load_reviews TO authenticated;
GRANT ALL ON TABLE public.load_reviews TO service_role;

--
-- Name: TABLE load_tallies; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.load_tallies TO authenticated;
GRANT ALL ON TABLE public.load_tallies TO service_role;

--
-- Name: SEQUENCE load_tallies_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.load_tallies_id_seq TO anon;
GRANT ALL ON SEQUENCE public.load_tallies_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.load_tallies_id_seq TO service_role;

--
-- Name: TABLE loads; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.loads TO authenticated;
GRANT ALL ON TABLE public.loads TO service_role;

--
-- Name: SEQUENCE loads_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.loads_id_seq TO anon;
GRANT ALL ON SEQUENCE public.loads_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.loads_id_seq TO service_role;

--
-- Name: TABLE mill_attendance; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_attendance TO authenticated;
GRANT ALL ON TABLE public.mill_attendance TO service_role;

--
-- Name: SEQUENCE mill_attendance_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_attendance_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_attendance_id_seq TO service_role;

--
-- Name: TABLE mill_cash; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_cash TO authenticated;
GRANT ALL ON TABLE public.mill_cash TO service_role;

--
-- Name: SEQUENCE mill_cash_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_cash_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_cash_id_seq TO service_role;

--
-- Name: TABLE mill_days; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_days TO authenticated;
GRANT ALL ON TABLE public.mill_days TO service_role;

--
-- Name: SEQUENCE mill_days_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_days_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_days_id_seq TO service_role;

--
-- Name: TABLE mill_expenses; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_expenses TO authenticated;
GRANT ALL ON TABLE public.mill_expenses TO service_role;

--
-- Name: SEQUENCE mill_expenses_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_expenses_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_expenses_id_seq TO service_role;

--
-- Name: TABLE mill_history; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.mill_history TO authenticated;
GRANT ALL ON TABLE public.mill_history TO service_role;

--
-- Name: SEQUENCE mill_history_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_history_id_seq TO service_role;

--
-- Name: TABLE mill_incoming; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_incoming TO authenticated;
GRANT ALL ON TABLE public.mill_incoming TO service_role;

--
-- Name: SEQUENCE mill_incoming_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_incoming_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_incoming_id_seq TO service_role;

--
-- Name: TABLE mill_labour; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_labour TO authenticated;
GRANT ALL ON TABLE public.mill_labour TO service_role;

--
-- Name: SEQUENCE mill_labour_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_labour_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_labour_id_seq TO service_role;

--
-- Name: TABLE mill_outgoing; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_outgoing TO authenticated;
GRANT ALL ON TABLE public.mill_outgoing TO service_role;

--
-- Name: SEQUENCE mill_outgoing_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_outgoing_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_outgoing_id_seq TO service_role;

--
-- Name: TABLE mill_production; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_production TO authenticated;
GRANT ALL ON TABLE public.mill_production TO service_role;

--
-- Name: SEQUENCE mill_production_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_production_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_production_id_seq TO service_role;

--
-- Name: TABLE mill_stock; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_stock TO authenticated;
GRANT ALL ON TABLE public.mill_stock TO service_role;

--
-- Name: SEQUENCE mill_stock_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_stock_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_stock_id_seq TO service_role;

--
-- Name: TABLE mill_suppliers; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_suppliers TO authenticated;
GRANT ALL ON TABLE public.mill_suppliers TO service_role;

--
-- Name: SEQUENCE mill_suppliers_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_suppliers_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_suppliers_id_seq TO service_role;

--
-- Name: TABLE mill_units; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_units TO authenticated;
GRANT ALL ON TABLE public.mill_units TO service_role;

--
-- Name: SEQUENCE mill_units_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_units_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_units_id_seq TO service_role;

--
-- Name: TABLE mill_workers; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.mill_workers TO authenticated;
GRANT ALL ON TABLE public.mill_workers TO service_role;

--
-- Name: SEQUENCE mill_workers_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.mill_workers_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.mill_workers_id_seq TO service_role;

--
-- Name: TABLE parties; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.parties TO authenticated;
GRANT ALL ON TABLE public.parties TO service_role;

--
-- Name: SEQUENCE parties_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.parties_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.parties_id_seq TO service_role;

--
-- Name: TABLE password_resets; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.password_resets TO authenticated;
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.password_resets TO service_role;

--
-- Name: SEQUENCE password_resets_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.password_resets_id_seq TO service_role;

--
-- Name: TABLE payments; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.payments TO authenticated;
GRANT ALL ON TABLE public.payments TO service_role;

--
-- Name: SEQUENCE payments_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.payments_id_seq TO anon;
GRANT ALL ON SEQUENCE public.payments_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.payments_id_seq TO service_role;

--
-- Name: TABLE profiles; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.profiles TO authenticated;
GRANT ALL ON TABLE public.profiles TO service_role;

--
-- Name: TABLE sawmill_contacts; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.sawmill_contacts TO authenticated;
GRANT ALL ON TABLE public.sawmill_contacts TO service_role;

--
-- Name: TABLE sawmill_rates; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.sawmill_rates TO authenticated;
GRANT ALL ON TABLE public.sawmill_rates TO service_role;

--
-- Name: SEQUENCE sawmill_rates_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.sawmill_rates_id_seq TO anon;
GRANT ALL ON SEQUENCE public.sawmill_rates_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.sawmill_rates_id_seq TO service_role;

--
-- Name: TABLE sawmill_tax; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.sawmill_tax TO authenticated;
GRANT ALL ON TABLE public.sawmill_tax TO service_role;

--
-- Name: TABLE sawmills; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.sawmills TO authenticated;
GRANT ALL ON TABLE public.sawmills TO service_role;

--
-- Name: SEQUENCE sawmills_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.sawmills_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.sawmills_id_seq TO service_role;

--
-- Name: TABLE v_allocations; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.v_allocations TO authenticated;
GRANT ALL ON TABLE public.v_allocations TO service_role;

--
-- Name: TABLE v_balances; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.v_balances TO authenticated;
GRANT ALL ON TABLE public.v_balances TO service_role;

--
-- Name: TABLE v_lines; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.v_lines TO authenticated;
GRANT ALL ON TABLE public.v_lines TO service_role;

--
-- Name: TABLE v_loads; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.v_loads TO authenticated;
GRANT ALL ON TABLE public.v_loads TO service_role;

--
-- Name: TABLE v_mill_cash; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.v_mill_cash TO authenticated;
GRANT SELECT ON TABLE public.v_mill_cash TO service_role;

--
-- Name: TABLE vehicle_runs; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.vehicle_runs TO authenticated;
GRANT ALL ON TABLE public.vehicle_runs TO service_role;

--
-- Name: SEQUENCE vehicle_runs_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.vehicle_runs_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.vehicle_runs_id_seq TO service_role;

--
-- Name: TABLE vehicles; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.vehicles TO authenticated;
GRANT ALL ON TABLE public.vehicles TO service_role;

--
-- Name: SEQUENCE vehicles_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.vehicles_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.vehicles_id_seq TO service_role;

--
-- Name: TABLE weekly_targets; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE public.weekly_targets TO authenticated;
GRANT ALL ON TABLE public.weekly_targets TO service_role;

--
-- Name: TABLE wood_types; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.wood_types TO authenticated;
GRANT ALL ON TABLE public.wood_types TO service_role;

--
-- Name: DEFAULT PRIVILEGES FOR SEQUENCES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO service_role;

--
-- Name: DEFAULT PRIVILEGES FOR FUNCTIONS; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON FUNCTIONS TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON FUNCTIONS TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON FUNCTIONS TO service_role;

--
-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO service_role;

--
-- PostgreSQL database dump complete
--

-- ---------------------------------------------------------------------------
-- Lookup lists and settings
-- ---------------------------------------------------------------------------

-- Data for Name: app_settings; Type: TABLE DATA; Schema: public; Owner: postgres

INSERT INTO public.app_settings (key, value, label) VALUES ('size_auto', 0, 'Set size grade from length automatically (1 = on)');
INSERT INTO public.app_settings (key, value, label) VALUES ('driver_photo_required', 1, 'Driver photo with truck is compulsory (1 = yes)');
INSERT INTO public.app_settings (key, value, label) VALUES ('size_small_below_ft', 3, 'Small: shorter than (ft)');
INSERT INTO public.app_settings (key, value, label) VALUES ('size_large_from_ft', 5, 'Large: from (ft)');
INSERT INTO public.app_settings (key, value, label) VALUES ('tally_len_max_ft', 8.5, 'Tally grid: longest length shown (ft)');
INSERT INTO public.app_settings (key, value, label) VALUES ('tally_width_min_in', 4, 'Tally grid: narrowest width shown (in)');
INSERT INTO public.app_settings (key, value, label) VALUES ('tally_width_max_in', 11, 'Tally grid: widest width shown (in)');
INSERT INTO public.app_settings (key, value, label) VALUES ('mill_days_back', 7, 'Mill staff can fill a day that is not saved yet, up to this many days back (0 = today only)');
INSERT INTO public.app_settings (key, value, label) VALUES ('weigh_slip_required', 0, 'Weigh slips are compulsory before Loaded (1 = yes; 0 = optional, the owner''s choice of 6 Dec 2026)');

-- Data for Name: expense_categories; Type: TABLE DATA; Schema: public; Owner: postgres

INSERT INTO public.expense_categories (name, sort, active) VALUES ('Truck Freight', 1, true);
INSERT INTO public.expense_categories (name, sort, active) VALUES ('Fuel', 2, true);
INSERT INTO public.expense_categories (name, sort, active) VALUES ('Toll', 3, true);
INSERT INTO public.expense_categories (name, sort, active) VALUES ('Hamali / Loading', 4, true);
INSERT INTO public.expense_categories (name, sort, active) VALUES ('Unloading', 5, true);
INSERT INTO public.expense_categories (name, sort, active) VALUES ('Weighbridge Charges', 6, true);
INSERT INTO public.expense_categories (name, sort, active) VALUES ('Other Travel Expenses', 99, true);

-- Data for Name: wood_types; Type: TABLE DATA; Schema: public; Owner: postgres

INSERT INTO public.wood_types (name, sort, active) VALUES ('Country Wood', 1, true);
INSERT INTO public.wood_types (name, sort, active) VALUES ('Acacia', 2, true);
INSERT INTO public.wood_types (name, sort, active) VALUES ('Teak', 3, true);
INSERT INTO public.wood_types (name, sort, active) VALUES ('Other', 99, true);
INSERT INTO public.wood_types (name, sort, active) VALUES ('Mango', 4, true);

-- ---------------------------------------------------------------------------
-- Sign-up hook: every new login gets a profile (inactive until approved;
-- the very first login becomes the owner).
-- ---------------------------------------------------------------------------
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

-- ---------------------------------------------------------------------------
-- Photos and documents: private bucket. Expense receipts (expenses/...) can only
-- be opened by people who may see money.
-- ---------------------------------------------------------------------------
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('lorry-files', 'lorry-files', false, 10485760,
        '{image/jpeg,image/png,image/webp,image/heic,image/heif,application/pdf}')
on conflict (id) do nothing;

create policy "lorry files: members upload" on storage.objects for insert to authenticated
  with check (bucket_id = 'lorry-files' and (select public.is_member()));
create policy "lorry files: members read" on storage.objects for select to authenticated
  using (bucket_id = 'lorry-files' and (select public.is_member())
         and (name not like 'expenses/%' or (select public.has_perm('expenses')) or (select public.has_perm('finance')))
         and (name not like 'final/%' or (select public.has_perm('finance'))));
create policy "lorry files: owner or uploader deletes" on storage.objects for delete to authenticated
  using (bucket_id = 'lorry-files' and ((select public.is_owner()) or (owner = (select auth.uid()) and (select public.is_member()))));

-- ---------------------------------------------------------------------------
-- Exact access rights. Supabase grants everything to anon/authenticated on new
-- objects by default; these lines set each table, view, sequence and function
-- to exactly what the app needs (the anonymous key reaches no table at all).
-- ---------------------------------------------------------------------------
revoke all on table public.activity from anon;
revoke all on table public.activity from authenticated; grant REFERENCES, SELECT, TRIGGER, TRUNCATE on table public.activity to authenticated;
revoke all on table public.activity from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.activity to service_role;
revoke all on sequence public.activity_id_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.activity_id_seq to anon;
revoke all on sequence public.activity_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.activity_id_seq to authenticated;
revoke all on sequence public.activity_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.activity_id_seq to service_role;
revoke all on table public.app_settings from anon;
revoke all on table public.app_settings from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.app_settings to authenticated;
revoke all on table public.app_settings from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.app_settings to service_role;
revoke all on table public.expense_categories from anon;
revoke all on table public.expense_categories from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.expense_categories to authenticated;
revoke all on table public.expense_categories from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.expense_categories to service_role;
revoke all on table public.line_prices from anon;
revoke all on table public.line_prices from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.line_prices to authenticated;
revoke all on table public.line_prices from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.line_prices to service_role;
revoke all on table public.load_allocations from anon;
revoke all on table public.load_allocations from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_allocations to authenticated;
revoke all on table public.load_allocations from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_allocations to service_role;
revoke all on sequence public.load_allocations_id_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.load_allocations_id_seq to anon;
revoke all on sequence public.load_allocations_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.load_allocations_id_seq to authenticated;
revoke all on sequence public.load_allocations_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.load_allocations_id_seq to service_role;
revoke all on table public.load_billing from anon;
revoke all on table public.load_billing from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_billing to authenticated;
revoke all on table public.load_billing from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_billing to service_role;
revoke all on table public.load_costs from anon;
revoke all on table public.load_costs from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_costs to authenticated;
revoke all on table public.load_costs from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_costs to service_role;
revoke all on sequence public.load_costs_id_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.load_costs_id_seq to anon;
revoke all on sequence public.load_costs_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.load_costs_id_seq to authenticated;
revoke all on sequence public.load_costs_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.load_costs_id_seq to service_role;
revoke all on table public.load_files from anon;
revoke all on table public.load_files from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_files to authenticated;
revoke all on table public.load_files from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_files to service_role;
revoke all on sequence public.load_files_id_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.load_files_id_seq to anon;
revoke all on sequence public.load_files_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.load_files_id_seq to authenticated;
revoke all on sequence public.load_files_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.load_files_id_seq to service_role;
revoke all on table public.load_lines from anon;
revoke all on table public.load_lines from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_lines to authenticated;
revoke all on table public.load_lines from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_lines to service_role;
revoke all on sequence public.load_lines_id_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.load_lines_id_seq to anon;
revoke all on sequence public.load_lines_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.load_lines_id_seq to authenticated;
revoke all on sequence public.load_lines_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.load_lines_id_seq to service_role;
revoke all on sequence public.load_no_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.load_no_seq to anon;
revoke all on sequence public.load_no_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.load_no_seq to authenticated;
revoke all on sequence public.load_no_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.load_no_seq to service_role;
revoke all on table public.load_reviews from anon;
revoke all on table public.load_reviews from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_reviews to authenticated;
revoke all on table public.load_reviews from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_reviews to service_role;
revoke all on table public.load_tallies from anon;
revoke all on table public.load_tallies from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_tallies to authenticated;
revoke all on table public.load_tallies from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.load_tallies to service_role;
revoke all on sequence public.load_tallies_id_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.load_tallies_id_seq to anon;
revoke all on sequence public.load_tallies_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.load_tallies_id_seq to authenticated;
revoke all on sequence public.load_tallies_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.load_tallies_id_seq to service_role;
revoke all on table public.loads from anon;
revoke all on table public.loads from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.loads to authenticated;
revoke all on table public.loads from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.loads to service_role;
revoke all on sequence public.loads_id_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.loads_id_seq to anon;
revoke all on sequence public.loads_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.loads_id_seq to authenticated;
revoke all on sequence public.loads_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.loads_id_seq to service_role;
revoke all on table public.parties from anon;
revoke all on table public.parties from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.parties to authenticated;
revoke all on table public.parties from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.parties to service_role;
revoke all on sequence public.parties_id_seq from anon;
revoke all on sequence public.parties_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.parties_id_seq to authenticated;
revoke all on sequence public.parties_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.parties_id_seq to service_role;
revoke all on table public.payments from anon;
revoke all on table public.payments from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.payments to authenticated;
revoke all on table public.payments from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.payments to service_role;
revoke all on sequence public.payments_id_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.payments_id_seq to anon;
revoke all on sequence public.payments_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.payments_id_seq to authenticated;
revoke all on sequence public.payments_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.payments_id_seq to service_role;
revoke all on table public.profiles from anon;
revoke all on table public.profiles from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.profiles to authenticated;
revoke all on table public.profiles from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.profiles to service_role;
revoke all on table public.sawmill_rates from anon;
revoke all on table public.sawmill_rates from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.sawmill_rates to authenticated;
revoke all on table public.sawmill_rates from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.sawmill_rates to service_role;
revoke all on sequence public.sawmill_rates_id_seq from anon; grant SELECT, UPDATE, USAGE on sequence public.sawmill_rates_id_seq to anon;
revoke all on sequence public.sawmill_rates_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.sawmill_rates_id_seq to authenticated;
revoke all on sequence public.sawmill_rates_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.sawmill_rates_id_seq to service_role;
revoke all on table public.attendance from anon;
revoke all on table public.attendance from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.attendance to authenticated;
revoke all on table public.attendance from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.attendance to service_role;
revoke all on table public.day_visits from anon;
revoke all on table public.day_visits from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.day_visits to authenticated;
revoke all on table public.day_visits from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.day_visits to service_role;
revoke all on table public.holidays from anon;
revoke all on table public.holidays from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.holidays to authenticated;
revoke all on table public.holidays from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.holidays to service_role;
revoke all on table public.weekly_targets from anon;
revoke all on table public.weekly_targets from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.weekly_targets to authenticated;
revoke all on table public.weekly_targets from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.weekly_targets to service_role;
revoke all on table public.attendance_history from anon;
revoke all on table public.attendance_history from authenticated; grant SELECT on table public.attendance_history to authenticated;
revoke all on table public.attendance_history from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.attendance_history to service_role;
revoke all on sequence public.attendance_id_seq from anon;
revoke all on sequence public.attendance_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.attendance_id_seq to authenticated;
revoke all on sequence public.attendance_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.attendance_id_seq to service_role;
revoke all on sequence public.day_visits_id_seq from anon;
revoke all on sequence public.day_visits_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.day_visits_id_seq to authenticated;
revoke all on sequence public.day_visits_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.day_visits_id_seq to service_role;
revoke all on sequence public.attendance_history_id_seq from anon;
revoke all on sequence public.attendance_history_id_seq from authenticated;
revoke all on sequence public.attendance_history_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.attendance_history_id_seq to service_role;
revoke all on table public.mill_units from anon;
revoke all on table public.mill_units from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.mill_units to authenticated;
revoke all on table public.mill_units from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.mill_units to service_role;
revoke all on table public.mill_workers from anon;
revoke all on table public.mill_workers from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.mill_workers to authenticated;
revoke all on table public.mill_workers from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.mill_workers to service_role;
revoke all on table public.mill_attendance from anon;
revoke all on table public.mill_attendance from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.mill_attendance to authenticated;
revoke all on table public.mill_attendance from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.mill_attendance to service_role;
revoke all on table public.vehicles from anon;
revoke all on table public.vehicles from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.vehicles to authenticated;
revoke all on table public.vehicles from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.vehicles to service_role;
revoke all on table public.vehicle_runs from anon;
revoke all on table public.vehicle_runs from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.vehicle_runs to authenticated;
revoke all on table public.vehicle_runs from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.vehicle_runs to service_role;
revoke all on table public.mill_expenses from anon;
revoke all on table public.mill_expenses from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.mill_expenses to authenticated;
revoke all on table public.mill_expenses from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.mill_expenses to service_role;
revoke all on table public.mill_history from anon;
revoke all on table public.mill_history from authenticated; grant SELECT on table public.mill_history to authenticated;
revoke all on table public.mill_history from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.mill_history to service_role;
revoke all on sequence public.mill_units_id_seq from anon;
revoke all on sequence public.mill_units_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.mill_units_id_seq to authenticated;
revoke all on sequence public.mill_units_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.mill_units_id_seq to service_role;
revoke all on sequence public.mill_workers_id_seq from anon;
revoke all on sequence public.mill_workers_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.mill_workers_id_seq to authenticated;
revoke all on sequence public.mill_workers_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.mill_workers_id_seq to service_role;
revoke all on sequence public.mill_attendance_id_seq from anon;
revoke all on sequence public.mill_attendance_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.mill_attendance_id_seq to authenticated;
revoke all on sequence public.mill_attendance_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.mill_attendance_id_seq to service_role;
revoke all on sequence public.vehicles_id_seq from anon;
revoke all on sequence public.vehicles_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.vehicles_id_seq to authenticated;
revoke all on sequence public.vehicles_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.vehicles_id_seq to service_role;
revoke all on sequence public.vehicle_runs_id_seq from anon;
revoke all on sequence public.vehicle_runs_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.vehicle_runs_id_seq to authenticated;
revoke all on sequence public.vehicle_runs_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.vehicle_runs_id_seq to service_role;
revoke all on sequence public.mill_expenses_id_seq from anon;
revoke all on sequence public.mill_expenses_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.mill_expenses_id_seq to authenticated;
revoke all on sequence public.mill_expenses_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.mill_expenses_id_seq to service_role;
revoke all on sequence public.mill_history_id_seq from anon;
revoke all on sequence public.mill_history_id_seq from authenticated;
revoke all on sequence public.mill_history_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.mill_history_id_seq to service_role;
revoke all on table public.sawmill_contacts from anon;
revoke all on table public.sawmill_contacts from authenticated; grant DELETE, INSERT, SELECT, UPDATE on table public.sawmill_contacts to authenticated;
revoke all on table public.sawmill_contacts from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.sawmill_contacts to service_role;
revoke all on table public.sawmills from anon;
revoke all on table public.sawmills from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.sawmills to authenticated;
revoke all on table public.sawmills from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.sawmills to service_role;
revoke all on sequence public.sawmills_id_seq from anon;
revoke all on sequence public.sawmills_id_seq from authenticated; grant SELECT, UPDATE, USAGE on sequence public.sawmills_id_seq to authenticated;
revoke all on sequence public.sawmills_id_seq from service_role; grant SELECT, UPDATE, USAGE on sequence public.sawmills_id_seq to service_role;
revoke all on table public.v_allocations from anon;
revoke all on table public.v_allocations from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.v_allocations to authenticated;
revoke all on table public.v_allocations from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.v_allocations to service_role;
revoke all on table public.v_balances from anon;
revoke all on table public.v_balances from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.v_balances to authenticated;
revoke all on table public.v_balances from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.v_balances to service_role;
revoke all on table public.v_lines from anon;
revoke all on table public.v_lines from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.v_lines to authenticated;
revoke all on table public.v_lines from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.v_lines to service_role;
revoke all on table public.v_loads from anon;
revoke all on table public.v_loads from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.v_loads to authenticated;
revoke all on table public.v_loads from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.v_loads to service_role;
revoke all on table public.wood_types from anon;
revoke all on table public.wood_types from authenticated; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.wood_types to authenticated;
revoke all on table public.wood_types from service_role; grant DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE on table public.wood_types to service_role;
revoke all on function public.v2_stamp() from public; grant execute on function public.v2_stamp() to public;
revoke all on function public.jsonb_diff(o jsonb, n jsonb, skip text[]) from public;
revoke all on function public.is_member() from public;
revoke all on function public.is_owner() from public;
revoke all on function public.handle_new_user() from public;
revoke all on function public.v2_touch(p_load bigint) from public;
revoke all on function public.v2_log() from public;
revoke all on function public.v2_setting(p_key text) from public;
revoke all on function public.v2_mark_checked(p_load_ids bigint[]) from public;
revoke all on function public.v2_line_rules() from public;
revoke all on function public.v2_stage_rules() from public;
revoke all on function public.v2_alloc_rules() from public;
revoke all on function public.size_grade_for(len numeric) from public;
revoke all on function public.v2_profile_guard() from public;
revoke all on function public.is_admin() from public;
revoke all on function public.v2_item_alloc() from public;
revoke all on function public.v2_is_major(p_entity text, p_action text, p_changes jsonb) from public;
revoke all on function public.v2_has_driver_photo(p_load bigint) from public;
revoke all on function public.v2_file_rules() from public;
revoke all on function public.v2_expense_rules() from public;
revoke all on function public.has_perm(p text) from public;
revoke all on function public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean) from public;
revoke all on function public.v2_tally_clean(p jsonb) from public; grant execute on function public.v2_tally_clean(p jsonb) to public;
revoke all on function public.v2_tally_totals(p jsonb) from public; grant execute on function public.v2_tally_totals(p jsonb) to public;
revoke all on function public.v2_tally_rules() from public;
revoke all on function public.v2_tally_items() from public;
revoke all on function public.v2_stamp() from anon; grant execute on function public.v2_stamp() to anon;
revoke all on function public.v2_stamp() from authenticated; grant execute on function public.v2_stamp() to authenticated;
revoke all on function public.v2_stamp() from service_role; grant execute on function public.v2_stamp() to service_role;
revoke all on function public.jsonb_diff(o jsonb, n jsonb, skip text[]) from anon;
revoke all on function public.jsonb_diff(o jsonb, n jsonb, skip text[]) from authenticated; grant execute on function public.jsonb_diff(o jsonb, n jsonb, skip text[]) to authenticated;
revoke all on function public.jsonb_diff(o jsonb, n jsonb, skip text[]) from service_role; grant execute on function public.jsonb_diff(o jsonb, n jsonb, skip text[]) to service_role;
revoke all on function public.is_member() from anon;
revoke all on function public.is_member() from authenticated; grant execute on function public.is_member() to authenticated;
revoke all on function public.is_member() from service_role; grant execute on function public.is_member() to service_role;
revoke all on function public.is_owner() from anon;
revoke all on function public.is_owner() from authenticated; grant execute on function public.is_owner() to authenticated;
revoke all on function public.is_owner() from service_role; grant execute on function public.is_owner() to service_role;
revoke all on function public.handle_new_user() from anon;
revoke all on function public.handle_new_user() from authenticated;
revoke all on function public.handle_new_user() from service_role; grant execute on function public.handle_new_user() to service_role;
revoke all on function public.v2_touch(p_load bigint) from anon;
revoke all on function public.v2_touch(p_load bigint) from authenticated;
revoke all on function public.v2_touch(p_load bigint) from service_role; grant execute on function public.v2_touch(p_load bigint) to service_role;
revoke all on function public.v2_log() from anon;
revoke all on function public.v2_log() from authenticated;
revoke all on function public.v2_log() from service_role; grant execute on function public.v2_log() to service_role;
revoke all on function public.v2_setting(p_key text) from anon;
revoke all on function public.v2_setting(p_key text) from authenticated; grant execute on function public.v2_setting(p_key text) to authenticated;
revoke all on function public.v2_setting(p_key text) from service_role; grant execute on function public.v2_setting(p_key text) to service_role;
revoke all on function public.v2_mark_checked(p_load_ids bigint[]) from anon;
revoke all on function public.v2_mark_checked(p_load_ids bigint[]) from authenticated; grant execute on function public.v2_mark_checked(p_load_ids bigint[]) to authenticated;
revoke all on function public.v2_mark_checked(p_load_ids bigint[]) from service_role; grant execute on function public.v2_mark_checked(p_load_ids bigint[]) to service_role;
revoke all on function public.v2_line_rules() from anon;
revoke all on function public.v2_line_rules() from authenticated;
revoke all on function public.v2_line_rules() from service_role; grant execute on function public.v2_line_rules() to service_role;
revoke all on function public.v2_stage_rules() from anon;
revoke all on function public.v2_stage_rules() from authenticated;
revoke all on function public.v2_stage_rules() from service_role; grant execute on function public.v2_stage_rules() to service_role;
revoke all on function public.v2_alloc_rules() from anon;
revoke all on function public.v2_alloc_rules() from authenticated;
revoke all on function public.v2_alloc_rules() from service_role; grant execute on function public.v2_alloc_rules() to service_role;
revoke all on function public.size_grade_for(len numeric) from anon;
revoke all on function public.size_grade_for(len numeric) from authenticated; grant execute on function public.size_grade_for(len numeric) to authenticated;
revoke all on function public.size_grade_for(len numeric) from service_role; grant execute on function public.size_grade_for(len numeric) to service_role;
revoke all on function public.v2_profile_guard() from anon;
revoke all on function public.v2_profile_guard() from authenticated;
revoke all on function public.v2_profile_guard() from service_role; grant execute on function public.v2_profile_guard() to service_role;
revoke all on function public.is_admin() from anon;
revoke all on function public.is_admin() from authenticated; grant execute on function public.is_admin() to authenticated;
revoke all on function public.is_admin() from service_role; grant execute on function public.is_admin() to service_role;
revoke all on function public.v2_is_major(p_entity text, p_action text, p_changes jsonb) from anon;
revoke all on function public.v2_is_major(p_entity text, p_action text, p_changes jsonb) from authenticated; grant execute on function public.v2_is_major(p_entity text, p_action text, p_changes jsonb) to authenticated;
revoke all on function public.v2_is_major(p_entity text, p_action text, p_changes jsonb) from service_role; grant execute on function public.v2_is_major(p_entity text, p_action text, p_changes jsonb) to service_role;
revoke all on function public.v2_item_alloc() from anon;
revoke all on function public.v2_item_alloc() from authenticated;
revoke all on function public.v2_item_alloc() from service_role; grant execute on function public.v2_item_alloc() to service_role;
revoke all on function public.v2_has_driver_photo(p_load bigint) from anon;
revoke all on function public.v2_has_driver_photo(p_load bigint) from authenticated; grant execute on function public.v2_has_driver_photo(p_load bigint) to authenticated;
revoke all on function public.v2_has_driver_photo(p_load bigint) from service_role; grant execute on function public.v2_has_driver_photo(p_load bigint) to service_role;
revoke all on function public.v2_file_rules() from anon;
revoke all on function public.v2_file_rules() from authenticated;
revoke all on function public.v2_file_rules() from service_role; grant execute on function public.v2_file_rules() to service_role;
revoke all on function public.v2_expense_rules() from anon;
revoke all on function public.v2_expense_rules() from authenticated;
revoke all on function public.v2_expense_rules() from service_role; grant execute on function public.v2_expense_rules() to service_role;
revoke all on function public.has_perm(p text) from anon;
revoke all on function public.has_perm(p text) from authenticated; grant execute on function public.has_perm(p text) to authenticated;
revoke all on function public.has_perm(p text) from service_role; grant execute on function public.has_perm(p text) to service_role;
revoke all on function public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean) from anon;
revoke all on function public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean) from authenticated; grant execute on function public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean) to authenticated;
revoke all on function public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean) from service_role; grant execute on function public.v2_post_note(p_load bigint, p_message text, p_admin_only boolean) to service_role;
revoke all on function public.v2_tally_clean(p jsonb) from anon; grant execute on function public.v2_tally_clean(p jsonb) to anon;
revoke all on function public.v2_tally_clean(p jsonb) from authenticated; grant execute on function public.v2_tally_clean(p jsonb) to authenticated;
revoke all on function public.v2_tally_clean(p jsonb) from service_role; grant execute on function public.v2_tally_clean(p jsonb) to service_role;
revoke all on function public.v2_tally_totals(p jsonb) from anon; grant execute on function public.v2_tally_totals(p jsonb) to anon;
revoke all on function public.v2_tally_totals(p jsonb) from authenticated; grant execute on function public.v2_tally_totals(p jsonb) to authenticated;
revoke all on function public.v2_tally_totals(p jsonb) from service_role; grant execute on function public.v2_tally_totals(p jsonb) to service_role;
revoke all on function public.v2_tally_rules() from anon;
revoke all on function public.v2_tally_rules() from authenticated;
revoke all on function public.v2_tally_rules() from service_role; grant execute on function public.v2_tally_rules() to service_role;
revoke all on function public.v2_tally_items() from anon;
revoke all on function public.v2_tally_items() from authenticated;
revoke all on function public.v2_tally_items() from service_role; grant execute on function public.v2_tally_items() to service_role;

revoke all on function public.v2_office() from public;
revoke all on function public.v2_office() from anon;
revoke all on function public.v2_office() from authenticated; grant execute on function public.v2_office() to authenticated;
revoke all on function public.v2_office() from service_role; grant execute on function public.v2_office() to service_role;
revoke all on function public.v2_contact_stamp() from public;
revoke all on function public.v2_contact_stamp() from anon;
revoke all on function public.v2_contact_stamp() from authenticated;
revoke all on function public.v2_contact_stamp() from service_role; grant execute on function public.v2_contact_stamp() to service_role;

revoke all on function public.v2_today() from public;
revoke all on function public.v2_today() from anon;
revoke all on function public.v2_today() from authenticated; grant execute on function public.v2_today() to authenticated;
revoke all on function public.v2_today() from service_role; grant execute on function public.v2_today() to service_role;
revoke all on function public.v2_day_rules() from public;
revoke all on function public.v2_day_rules() from anon;
revoke all on function public.v2_day_rules() from authenticated;
revoke all on function public.v2_day_rules() from service_role; grant execute on function public.v2_day_rules() to service_role;
revoke all on function public.v2_day_history() from public;
revoke all on function public.v2_day_history() from anon;
revoke all on function public.v2_day_history() from authenticated;
revoke all on function public.v2_day_history() from service_role; grant execute on function public.v2_day_history() to service_role;
revoke all on function public.v2_target_stamp() from public;
revoke all on function public.v2_target_stamp() from anon;
revoke all on function public.v2_target_stamp() from authenticated;
revoke all on function public.v2_target_stamp() from service_role; grant execute on function public.v2_target_stamp() to service_role;
revoke all on function public.v2_keeper(p_vehicle bigint) from public;
revoke all on function public.v2_keeper(p_vehicle bigint) from anon;
revoke all on function public.v2_keeper(p_vehicle bigint) from authenticated; grant execute on function public.v2_keeper(p_vehicle bigint) to authenticated;
revoke all on function public.v2_keeper(p_vehicle bigint) from service_role; grant execute on function public.v2_keeper(p_vehicle bigint) to service_role;
revoke all on function public.v2_mill_rules() from public;
revoke all on function public.v2_mill_rules() from anon;
revoke all on function public.v2_mill_rules() from authenticated;
revoke all on function public.v2_mill_rules() from service_role; grant execute on function public.v2_mill_rules() to service_role;
revoke all on function public.v2_mill_history() from public;
revoke all on function public.v2_mill_history() from anon;
revoke all on function public.v2_mill_history() from authenticated;
revoke all on function public.v2_mill_history() from service_role; grant execute on function public.v2_mill_history() to service_role;
revoke all on function public.v2_mill_stamp() from public;
revoke all on function public.v2_mill_stamp() from anon;
revoke all on function public.v2_mill_stamp() from authenticated;
revoke all on function public.v2_mill_stamp() from service_role; grant execute on function public.v2_mill_stamp() to service_role;

-- 3.18 (021): logins for one mill, forgot password, freight paid by, bill GST, sawmill GST, the mill day book
revoke all on function public.v2_my_unit() from public;
revoke all on function public.v2_my_unit() from anon;
revoke all on function public.v2_my_unit() from authenticated; grant execute on function public.v2_my_unit() to authenticated;
revoke all on function public.v2_my_unit() from service_role; grant execute on function public.v2_my_unit() to service_role;
revoke all on function public.v2_mill_book(p_unit bigint) from public;
revoke all on function public.v2_mill_book(p_unit bigint) from anon;
revoke all on function public.v2_mill_book(p_unit bigint) from authenticated; grant execute on function public.v2_mill_book(p_unit bigint) to authenticated;
revoke all on function public.v2_mill_book(p_unit bigint) from service_role; grant execute on function public.v2_mill_book(p_unit bigint) to service_role;
revoke all on function public.v2_worker_unit(p_worker bigint) from public;
revoke all on function public.v2_worker_unit(p_worker bigint) from anon;
revoke all on function public.v2_worker_unit(p_worker bigint) from authenticated; grant execute on function public.v2_worker_unit(p_worker bigint) to authenticated;
revoke all on function public.v2_worker_unit(p_worker bigint) from service_role; grant execute on function public.v2_worker_unit(p_worker bigint) to service_role;
revoke all on function public.v2_sees_profile(p_role text, p_unit bigint) from public;
revoke all on function public.v2_sees_profile(p_role text, p_unit bigint) from anon;
revoke all on function public.v2_sees_profile(p_role text, p_unit bigint) from authenticated; grant execute on function public.v2_sees_profile(p_role text, p_unit bigint) to authenticated;
revoke all on function public.v2_sees_profile(p_role text, p_unit bigint) from service_role; grant execute on function public.v2_sees_profile(p_role text, p_unit bigint) to service_role;
revoke all on function public.approve_password_reset(p_id bigint) from public;
revoke all on function public.approve_password_reset(p_id bigint) from anon;
revoke all on function public.approve_password_reset(p_id bigint) from authenticated; grant execute on function public.approve_password_reset(p_id bigint) to authenticated;
revoke all on function public.approve_password_reset(p_id bigint) from service_role; grant execute on function public.approve_password_reset(p_id bigint) to service_role;
revoke all on function public.cancel_password_reset(p_id bigint) from public;
revoke all on function public.cancel_password_reset(p_id bigint) from anon;
revoke all on function public.cancel_password_reset(p_id bigint) from authenticated; grant execute on function public.cancel_password_reset(p_id bigint) to authenticated;
revoke all on function public.cancel_password_reset(p_id bigint) from service_role; grant execute on function public.cancel_password_reset(p_id bigint) to service_role;
revoke all on function public.password_reset_redeem(p_login text, p_code text) from public;
revoke all on function public.password_reset_redeem(p_login text, p_code text) from anon;
revoke all on function public.password_reset_redeem(p_login text, p_code text) from authenticated;
revoke all on function public.password_reset_redeem(p_login text, p_code text) from service_role; grant execute on function public.password_reset_redeem(p_login text, p_code text) to service_role;
revoke all on function public.v2_bill_gst() from public;
revoke all on function public.v2_bill_gst() from anon;
revoke all on function public.v2_bill_gst() from authenticated;
revoke all on function public.v2_bill_gst() from service_role; grant execute on function public.v2_bill_gst() to service_role;
revoke all on function public.v2_mill_day_check() from public;
revoke all on function public.v2_mill_day_check() from anon;
revoke all on function public.v2_mill_day_check() from authenticated;
revoke all on function public.v2_mill_day_check() from service_role; grant execute on function public.v2_mill_day_check() to service_role;
revoke all on function public.request_password_reset(p_login text) from public;
revoke all on function public.request_password_reset(p_login text) from anon; grant execute on function public.request_password_reset(p_login text) to anon;
revoke all on function public.request_password_reset(p_login text) from authenticated; grant execute on function public.request_password_reset(p_login text) to authenticated;
revoke all on function public.request_password_reset(p_login text) from service_role; grant execute on function public.request_password_reset(p_login text) to service_role;
revoke all on table public.mill_production from anon, authenticated, service_role;
grant select, insert, update, delete on table public.mill_production to authenticated;
grant select, insert, update, delete, references, trigger, truncate on table public.mill_production to service_role;
revoke all on sequence public.mill_production_id_seq from anon, authenticated, service_role;
grant select, update, usage on sequence public.mill_production_id_seq to authenticated, service_role;
revoke all on table public.mill_incoming from anon, authenticated, service_role;
grant select, insert, update, delete on table public.mill_incoming to authenticated;
grant select, insert, update, delete, references, trigger, truncate on table public.mill_incoming to service_role;
revoke all on sequence public.mill_incoming_id_seq from anon, authenticated, service_role;
grant select, update, usage on sequence public.mill_incoming_id_seq to authenticated, service_role;
revoke all on table public.mill_outgoing from anon, authenticated, service_role;
grant select, insert, update, delete on table public.mill_outgoing to authenticated;
grant select, insert, update, delete, references, trigger, truncate on table public.mill_outgoing to service_role;
revoke all on sequence public.mill_outgoing_id_seq from anon, authenticated, service_role;
grant select, update, usage on sequence public.mill_outgoing_id_seq to authenticated, service_role;
revoke all on table public.mill_cash from anon, authenticated, service_role;
grant select, insert, update, delete on table public.mill_cash to authenticated;
grant select, insert, update, delete, references, trigger, truncate on table public.mill_cash to service_role;
revoke all on sequence public.mill_cash_id_seq from anon, authenticated, service_role;
grant select, update, usage on sequence public.mill_cash_id_seq to authenticated, service_role;
revoke all on table public.mill_labour from anon, authenticated, service_role;
grant select, insert, update, delete on table public.mill_labour to authenticated;
grant select, insert, update, delete, references, trigger, truncate on table public.mill_labour to service_role;
revoke all on sequence public.mill_labour_id_seq from anon, authenticated, service_role;
grant select, update, usage on sequence public.mill_labour_id_seq to authenticated, service_role;
revoke all on table public.mill_days from anon, authenticated, service_role;
grant select, insert, update, delete on table public.mill_days to authenticated;
grant select, insert, update, delete, references, trigger, truncate on table public.mill_days to service_role;
revoke all on sequence public.mill_days_id_seq from anon, authenticated, service_role;
grant select, update, usage on sequence public.mill_days_id_seq to authenticated, service_role;
revoke all on table public.mill_suppliers from anon, authenticated, service_role;
grant select, insert, update, delete on table public.mill_suppliers to authenticated;
grant select, insert, update, delete, references, trigger, truncate on table public.mill_suppliers to service_role;
revoke all on sequence public.mill_suppliers_id_seq from anon, authenticated, service_role;
grant select, update, usage on sequence public.mill_suppliers_id_seq to authenticated, service_role;
revoke all on table public.sawmill_tax from anon, authenticated, service_role;
grant select, insert, update, delete on table public.sawmill_tax to authenticated;
grant select, insert, update, delete, references, trigger, truncate on table public.sawmill_tax to service_role;
revoke all on table public.password_resets from anon, authenticated, service_role;
grant select on table public.password_resets to authenticated;
grant select, insert, update, delete on table public.password_resets to service_role;
revoke all on sequence public.password_resets_id_seq from anon, authenticated, service_role;
grant select, update, usage on sequence public.password_resets_id_seq to service_role;
revoke all on table public.v_mill_cash from anon, authenticated, service_role;
grant select on table public.v_mill_cash to authenticated, service_role;
-- 3.18.1 (022)
revoke all on function public.v2_mill_role_perms() from public;
revoke all on function public.v2_mill_role_perms() from anon;
revoke all on function public.v2_mill_role_perms() from authenticated;
revoke all on function public.v2_mill_role_perms() from service_role; grant execute on function public.v2_mill_role_perms() to service_role;

revoke all on function public.v2_mill_window(date) from public;
revoke all on function public.v2_mill_window(date) from anon;
revoke all on function public.v2_mill_day_open(bigint, date) from public;
revoke all on function public.v2_mill_day_open(bigint, date) from anon;
revoke all on table public.mill_stock from anon, authenticated, service_role;
grant select, insert, update, delete on table public.mill_stock to authenticated;
grant select, insert, update, delete, references, trigger, truncate on table public.mill_stock to service_role;
revoke all on sequence public.mill_stock_id_seq from anon, authenticated, service_role;
grant select, update, usage on sequence public.mill_stock_id_seq to authenticated, service_role;

-- ===================================================================
-- Update 025 (app 3.21, 7 Dec 2026): GST "Other" on a bill takes a percentage OR a typed amount.
-- Owner's request, in its lawful form: the taxable value is always the full sale value; a typed GST
-- amount needs a reason, and the change is kept in the bill's history (billing_log trigger).
-- Rollback: see 025_bill_gst_typed_amount_rollback.sql.

alter table public.load_billing
  add column if not exists gst_manual boolean not null default false,
  add column if not exists gst_reason text;

comment on column public.load_billing.gst_manual is 'true = the GST amount was typed by hand (GST rate "Other" → amount); gst_rate is then empty and gst_reason says why.';
comment on column public.load_billing.gst_reason is 'Why the GST amount was typed by hand. Required when gst_manual.';

alter table public.load_billing drop constraint if exists load_billing_gst_rate_needed;
alter table public.load_billing add constraint load_billing_gst_rate_needed
  check (gst_mode is null or gst_mode = 'none' or gst_rate is not null or gst_manual);
alter table public.load_billing drop constraint if exists load_billing_gst_manual_rules;
alter table public.load_billing add constraint load_billing_gst_manual_rules
  check (not gst_manual or (gst_mode in ('cgst_sgst', 'igst') and length(trim(coalesce(gst_reason, ''))) >= 3));
alter table public.load_billing drop constraint if exists load_billing_gst_reason_check;
alter table public.load_billing add constraint load_billing_gst_reason_check
  check (gst_reason is null or length(gst_reason) <= 500);

create or replace function public.v2_bill_gst() returns trigger
    language plpgsql
    set search_path to ''
    as $$
begin
  if new.gst_mode = 'none' then new.gst_rate := null; new.gst_amount := 0; new.gst_manual := false; new.gst_reason := null;
  elsif new.gst_manual then new.gst_rate := null;          -- typed amount: kept as typed, with its reason
  elsif new.gst_mode in ('cgst_sgst', 'igst') and new.gst_rate is not null then
    new.gst_amount := round(greatest(coalesce(new.sale_qty, 0) * coalesce(new.sale_rate, 0) + coalesce(new.sale_adjustment, 0), 0) * new.gst_rate / 100, 2);
    new.gst_reason := null;
  end if;
  return new;
end $$;

-- ===== 026_security_mill_logins_and_signup =====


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
