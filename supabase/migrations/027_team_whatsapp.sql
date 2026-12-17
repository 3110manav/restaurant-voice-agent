-- A second WhatsApp number for the restaurant: where a guest who asks for the restaurant team is sent (follows 025).
--
-- phone_stores.team_whatsapp is set by the owner on the dashboard (AI agent tab, "Restaurant team's number"). When a
-- guest says "two" on a call, their reason goes to this number, and the guest gets this number on WhatsApp to contact
-- the team. Empty (the default): owner_whatsapp is used for both, so guests then see the owner's number.
--
-- Run before deploying the code. Rollback: supabase/rollback/027_team_whatsapp_down.sql

begin;

alter table phone_stores add column if not exists team_whatsapp text;

commit;
