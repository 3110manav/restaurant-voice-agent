-- What Samvaad sends when a call starts, kept so we can see it without opening the server logs.
--
-- Why: one agent should answer for every restaurant, picking the restaurant from the number the guest dialled.
-- Samvaad's documentation doesn't list the dialled number among the fields it sends; this records every field
-- that does arrive (phone-like values cut to their last 4 digits), so one test call settles whether it is there
-- and under which name. It also records calls that reached no restaurant, which leave no phone_calls row.
--
-- ADDITIVE ONLY: one new table. Safe to run twice. Undo: supabase/rollback/016_samvaad_starts_down.sql

begin;

create table if not exists samvaad_starts (
  id             uuid primary key default gen_random_uuid(),
  received_at    timestamptz not null default now(),
  interaction_id text,
  body           jsonb not null,            -- ev ery field Samvaad sent; phone-like values masked to ...1234
  store_slug     text,                      -- the restaurant the call was given, or null
  outcome        text not null check (outcome in ('matched', 'no_restaurant'))
);
create index if not exists samvaad_starts_received_idx on samvaad_starts (received_at desc);

-- Backend only.
alter table samvaad_starts enable row level security;

commit;
