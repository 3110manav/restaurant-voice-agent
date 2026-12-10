-- What each call cost Sarthi, worked out from rates kept here instead of in the code (the "Call Cost Calculator"
-- tab of the Sarthi Revenue Model sheet).
--
--   call_pricing  one row per Sarvam plan. The row with is_active = true prices every call. To change a price, edit
--                 that row; to change plan, set is_active on another row (only one may be active). Readable by the
--                 backend only: no anon or signed-in access, so the rates stay confidential.
--   phone_calls   the cost of each finished call, with the rates it was priced at (old calls keep their price when
--                 the rates change later).
--
-- How a call is priced (pay as you go, 2 minutes = 120 s):
--   agent      = minutes started (ceil(seconds / 60))          x agent_rate_per_min       = 2 x 3.50 = 7.00
--   telephony  = pulses started  (ceil(seconds / pulse_secs))  x telephony_rate_per_pulse = 4 x 0.20 = 0.80
--   total      = agent + telephony (GST not included)                                     = 7.80
-- Browser test calls have no telephony. The phone number's monthly fee is not part of a call's cost.
--
-- ADDITIVE ONLY. Safe to re-run (the seed leaves rows you have edited alone). Rollback:
-- supabase/rollback/021_call_cost_down.sql

begin;

create table if not exists call_pricing (
  plan                     text primary key,                 -- pay_as_you_go, pro, growth, business, enterprise
  label                    text not null,
  agent_rate_per_min       numeric(10, 2) not null,          -- ₹ per started minute (Sarvam)
  monthly_minimum          numeric(12, 2) not null default 0,
  plan_min_minutes         int not null default 0,           -- minutes a month the plan is meant for
  telephony_pulse_seconds  int not null default 30,          -- telephony is billed per started pulse
  telephony_rate_per_pulse numeric(10, 2) not null,          -- ₹ per pulse
  phone_number_monthly     numeric(10, 2) not null default 0,
  gst_rate                 numeric(5, 4) not null default 0.18,
  is_active                boolean not null default false,
  updated_at               timestamptz not null default now(),
  check (agent_rate_per_min >= 0 and telephony_rate_per_pulse >= 0 and telephony_pulse_seconds > 0)
);
create unique index if not exists call_pricing_one_active on call_pricing (is_active) where is_active;

insert into call_pricing (plan, label, agent_rate_per_min, monthly_minimum, plan_min_minutes, telephony_pulse_seconds,
                          telephony_rate_per_pulse, phone_number_monthly, gst_rate, is_active)
values
  ('pay_as_you_go', 'Pay as you go', 3.50,      0,      0, 30, 0.20, 59, 0.18, true),
  ('pro',           'Pro',           3.25,   9999,   3000, 30, 0.20, 59, 0.18, false),
  ('growth',        'Growth',        3.15,  49999,  16000, 30, 0.20, 59, 0.18, false),
  ('business',      'Business',      3.00, 200000,  65000, 30, 0.20, 59, 0.18, false),
  ('enterprise',    'Enterprise',    2.50, 500000, 200000, 30, 0.20, 59, 0.18, false)
on conflict (plan) do nothing;

alter table call_pricing enable row level security;
revoke all on call_pricing from anon, authenticated;

alter table phone_calls
  add column if not exists channel         text,             -- 'phone' or 'browser' (browser calls have no telephony)
  add column if not exists call_seconds    numeric(10, 1),   -- the length Samvaad reported
  add column if not exists billed_minutes  int,
  add column if not exists agent_cost      numeric(10, 2),   -- ₹, GST not included
  add column if not exists telephony_pulses int,
  add column if not exists telephony_cost  numeric(10, 2),
  add column if not exists total_cost      numeric(10, 2),   -- agent_cost + telephony_cost
  add column if not exists pricing         jsonb;            -- the plan and rates this call was priced at

commit;
