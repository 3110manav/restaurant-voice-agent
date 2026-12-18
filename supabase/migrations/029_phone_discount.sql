-- A discount on phone orders, per restaurant (follows 028).
--
-- phone_stores.discount_mode:
--   'off'     (the default) no discount
--   'always'  every phone order gets discount_percent off the food
--   'on_ask'  only when the guest asks about an offer (the agent calls the apply_offer tool)
-- The discount is worked out in code (app/phone/ordering.py): the read-back, the WhatsApp bill, the order's total and
-- the order sent to Petpooja (orders.pos_meta.discount) all carry it. The agent never works out an amount.
--
-- Run before deploying the code. Rollback: supabase/rollback/029_phone_discount_down.sql

begin;

alter table phone_stores add column if not exists discount_mode text not null default 'off';
alter table phone_stores add column if not exists discount_percent numeric(5, 2) not null default 0;

do $$ begin
  alter table phone_stores add constraint phone_stores_discount_mode check (discount_mode in ('off', 'always', 'on_ask'));
exception when duplicate_object then null; end $$;

do $$ begin
  alter table phone_stores add constraint phone_stores_discount_percent check (discount_percent >= 0 and discount_percent <= 50);
exception when duplicate_object then null; end $$;

commit;
