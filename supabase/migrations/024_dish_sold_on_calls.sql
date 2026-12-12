-- Dishes the owner sells on phone orders (follows 017).
--
-- A Petpooja menu is the restaurant's whole offline menu: a sizzler or a dine-in platter is on it and in stock, but it
-- isn't delivered, so a phone order must not take it. dishes.is_available is the POS's (stock, written by every menu
-- push and stock webhook); dishes.sold_on_calls is the owner's switch in the console's Menu tab, and no POS sync ever
-- writes it. The agent offers a dish only when both are true, and says "not available" for the rest.
--
-- ADDITIVE ONLY. Safe to re-run. Rollback: supabase/rollback/024_dish_sold_on_calls_down.sql

begin;

alter table dishes add column if not exists sold_on_calls boolean not null default true;

commit;
