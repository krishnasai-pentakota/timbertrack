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
