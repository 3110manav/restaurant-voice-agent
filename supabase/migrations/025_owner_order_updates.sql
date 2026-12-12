-- Whether the restaurant gets its orders on WhatsApp (follows 002).
--
-- phone_stores.owner_order_updates is the owner's switch on the dashboard (AI agent tab). Off (the default): a new
-- order, a guest's "I've paid" and a guest's message about an order are not sent to the restaurant's WhatsApp; the
-- order is on the dashboard and, with Petpooja connected, in Petpooja. The customer's own messages (bill, UPI,
-- accepted...) are unchanged. Urgent alerts still go to owner_whatsapp: a guest asking for a call back, an order that
-- couldn't be saved or didn't reach Petpooja, a bill that couldn't reach the guest.
--
-- Every existing store starts OFF too. Rollback: supabase/rollback/025_owner_order_updates_down.sql

begin;

alter table phone_stores add column if not exists owner_order_updates boolean not null default false;

commit;
