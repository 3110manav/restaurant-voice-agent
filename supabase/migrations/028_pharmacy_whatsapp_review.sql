-- Pharmacy orders taken on WhatsApp and reviewed by the pharmacist on the dashboard (app/pharmacy/).
--
-- rx_drafts: the order a customer is putting together in the chat, one per store and phone number. It lives in the
-- database, not in memory, so a redeploy in the middle of a chat loses nothing. It is deleted once the order is sent
-- to the pharmacist (or the customer cancels).
--
-- orders gets the review fields. A WhatsApp pharmacy order is saved with status 'pending_review'; the pharmacist
-- approves it (status 'confirmed', with the delivery estimate and the bill amount) or rejects it ('rejected', with
-- a reason). The agent never approves anything itself.
--   rx_media     the photos and voice notes the customer sent: [{id, kind, mime, at, read: {...}}]
--   eta          the pharmacist's delivery estimate as shown to the customer ("30 minutes", "Tomorrow")
--   reviewed_at  when the pharmacist approved or rejected it
--   review_note  the rejection reason, or a note for the customer with the approval
--
-- Rollback: supabase/rollback/028_pharmacy_whatsapp_review_down.sql

begin;

create table if not exists rx_drafts (
  restaurant_id  uuid not null references restaurants(id) on delete cascade,
  phone          text not null,
  items          jsonb not null default '[]'::jsonb,
  media          jsonb not null default '[]'::jsonb,
  address        text,
  customer_name  text,
  stage          text not null default 'collecting' check (stage in ('collecting', 'confirming')),
  language       text,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  primary key (restaurant_id, phone)
);

alter table rx_drafts enable row level security;  -- the API writes with the service key; no client reads it

alter table orders add column if not exists rx_media    jsonb not null default '[]'::jsonb;
alter table orders add column if not exists eta         text;
alter table orders add column if not exists reviewed_at timestamptz;
alter table orders add column if not exists review_note text;

create index if not exists orders_pending_review_idx on orders (restaurant_id, created_at desc) where status = 'pending_review';

commit;
