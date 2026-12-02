-- Undo 020_payment_mode.sql: every restaurant is back to pay on delivery.
begin;
alter table orders drop column if exists payment_mode;
alter table phone_stores drop column if exists cod_available;
commit;
