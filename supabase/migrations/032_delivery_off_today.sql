-- "Pickup only today": the owner switches delivery off for the day from the dashboard (follows 031).
--
-- phone_stores.delivery_off_on: the day delivery is off (Indian date), or null. Only that day counts, so the next
-- morning delivery is back on by itself. A day runs until 4 am, so a late-night store switched off at 11 pm stays
-- off past midnight (app/phone/hours.py delivery_off).
-- While it is off, the agent says so in its greeting, takes pickup orders only and refuses a delivery.
--
-- Run before deploying the code. Rollback: supabase/rollback/032_delivery_off_today_down.sql

begin;

alter table phone_stores add column if not exists delivery_off_on date;

commit;
