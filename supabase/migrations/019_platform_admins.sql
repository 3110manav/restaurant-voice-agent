-- Sarthi HQ: people at Sarthi who can see every client restaurant's dashboard (orders, calls, transcripts, support,
-- menu), read-only, to answer a client's question without asking them for screenshots.
--
-- Being in platform_admins is the whole grant; app/hq.py enforces read-only. Every restaurant a platform admin
-- opens is written to hq_access_log, because they see the restaurant's customers' data.
--
-- Grant:  python -m app.hq grant you@example.com     Revoke:  python -m app.hq revoke you@example.com
-- ADDITIVE ONLY. Safe to re-run. Rollback: supabase/rollback/019_platform_admins_down.sql

begin;

create table if not exists platform_admins (
  user_id    uuid primary key references auth.users (id) on delete cascade,
  email      text,
  created_at timestamptz not null default now()
);

create table if not exists hq_access_log (
  id            uuid primary key default gen_random_uuid(),
  user_id       uuid not null,
  restaurant_id uuid references restaurants (id) on delete cascade,
  method        text not null,
  path          text not null,
  created_at    timestamptz not null default now()
);
create index if not exists hq_access_log_idx on hq_access_log (restaurant_id, created_at desc);

alter table platform_admins enable row level security;
alter table hq_access_log   enable row level security;
revoke all on platform_admins, hq_access_log from anon, authenticated;

commit;
