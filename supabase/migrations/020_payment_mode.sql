-- How guests pay for phone orders.
--   cod_available = true  (default): pay on delivery or at pickup (the UPI ID, if any, is offered as an option)
--   cod_available = false + a UPI ID: pay first. The bill carries the UPI ID and asks the guest to reply DONE; the
--                                     restaurant checks the payment and then accepts the order.
-- orders.payment_mode records which way an order was taken ('cod' or 'upi_first'), so the POS gets the right
-- payment type and Sarthi's WhatsApp number knows what a guest's "done" means.
--
-- ADDITIVE ONLY. Safe to re-run. Rollback: supabase/rollback/020_payment_mode_down.sql

begin;

alter table phone_stores add column if not exists cod_available boolean not null default true;
alter table orders add column if not exists payment_mode text check (payment_mode in ('cod', 'upi_first'));

commit;
