-- POS order relay (Petpooja phase 2): every order of a restaurant whose POS integration is live is sent to the POS
-- (save_order), and the POS reports back (accepted, food ready, dispatched, delivered, cancelled).
--
-- orders.pos_order_id / pos_status / pos_synced_at already exist (001). This adds the relay's own state, so the
-- owner's board can show "sent / failed / retrying" and a failed order is retried instead of lost.
--
-- ADDITIVE ONLY. Safe to re-run. Rollback: supabase/rollback/018_pos_orders_down.sql

begin;

alter table orders add column if not exists pos_relay_state text
  check (pos_relay_state in ('pending', 'sending', 'sent', 'failed', 'skipped'));
alter table orders add column if not exists pos_error text;
alter table orders add column if not exists pos_attempts int not null default 0;
-- What the POS told us besides the status: prep time, rider, cancel reason, which test case an order was.
alter table orders add column if not exists pos_meta jsonb not null default '{}'::jsonb;

create index if not exists orders_pos_retry_idx on orders (pos_relay_state, created_at)
  where pos_relay_state in ('pending', 'sending', 'failed');

commit;
