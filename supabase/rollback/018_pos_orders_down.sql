-- Undo 018_pos_orders.sql. Orders stay; only the relay bookkeeping goes.
begin;
drop index if exists orders_pos_retry_idx;
alter table orders drop column if exists pos_relay_state, drop column if exists pos_error,
  drop column if exists pos_attempts, drop column if exists pos_meta;
commit;
