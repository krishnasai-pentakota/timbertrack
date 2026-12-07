-- Rollback of update 025. Bills with a typed GST amount keep their amount as an old-style typed bill (gst_mode empty).
update public.load_billing set gst_mode = null where gst_manual;
alter table public.load_billing drop constraint if exists load_billing_gst_manual_rules;
alter table public.load_billing drop constraint if exists load_billing_gst_reason_check;
alter table public.load_billing drop constraint if exists load_billing_gst_rate_needed;
alter table public.load_billing add constraint load_billing_gst_rate_needed
  check (gst_mode is null or gst_mode = 'none' or gst_rate is not null);
create or replace function public.v2_bill_gst() returns trigger
    language plpgsql
    set search_path to ''
    as $$
begin
  if new.gst_mode = 'none' then new.gst_rate := null; new.gst_amount := 0;
  elsif new.gst_mode in ('cgst_sgst', 'igst') and new.gst_rate is not null then
    new.gst_amount := round(greatest(coalesce(new.sale_qty, 0) * coalesce(new.sale_rate, 0) + coalesce(new.sale_adjustment, 0), 0) * new.gst_rate / 100, 2);
  end if;
  return new;
end $$;
alter table public.load_billing drop column if exists gst_reason, drop column if exists gst_manual;
