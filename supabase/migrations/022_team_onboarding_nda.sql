-- The Sarthi team, field onboarding and per-restaurant NDAs.
--
--   team_members            Sarthi people allowed into the team pages, by the Google email they sign in with. HQ adds
--                           and removes them; there are no passwords. role 'admin' is HQ (verifies restaurants,
--                           writes NDAs, connects the POS, manages the team); 'field_agent' visits restaurants and
--                           sees only the ones they onboarded. user_id is filled the first time the person signs in.
--   restaurant_onboarding   What a field agent collected for a restaurant (owner contact, address, Petpooja restID),
--                           who collected it, and HQ's review of it. Once HQ has verified it, the owner gets into
--                           their portal by signing in with owner_email: the backend links them as owner then.
--   nda_templates           The master NDA HQ maintains. Every save is a new version; old versions stay.
--   restaurant_ndas         The NDA HQ sent to one restaurant, numbered per restaurant (v1, v2, ...). Its text is
--                           frozen when it is sent (with a SHA-256 of it), and the owner's signature is written to it
--                           once. Only one version per restaurant can be waiting for a signature.
--
-- The live gate: a restaurant can only be switched to live once it has a signed NDA. A trigger enforces it, so no
-- screen, script or SQL update can skip it. Restaurants already live stay live; new restaurants now start as draft.
--
-- Every new table is backend-only (RLS on, no policies, anon/authenticated lose all privileges), like 013 and 019.
-- ADDITIVE ONLY. Safe to re-run. Rollback: supabase/rollback/022_team_onboarding_nda_down.sql

begin;

-- ----------------------------------------------------------------------- team --

create table if not exists team_members (
  id          uuid primary key default gen_random_uuid(),
  email       text not null unique check (email = lower(btrim(email)) and email like '%_@_%'),
  name        text not null check (length(btrim(name)) between 2 and 80),
  phone       text,
  role        text not null check (role in ('admin', 'field_agent')),
  active      boolean not null default true,
  user_id     uuid unique references auth.users (id) on delete set null,
  added_by    uuid references team_members (id) on delete set null,
  last_seen_at timestamptz,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

-- ----------------------------------------------------------------- onboarding --

create table if not exists restaurant_onboarding (
  restaurant_id     uuid primary key references restaurants (id) on delete cascade,
  onboarded_by      uuid references team_members (id) on delete set null,
  owner_name        text not null,
  owner_phone       text not null,
  owner_email       text not null check (owner_email = lower(btrim(owner_email))),
  address           text,
  city              text,
  -- The restaurant's Petpooja restID / mapping code. HQ adds the credentials and connects the POS with it.
  pos_restaurant_id text,
  notes             text not null default '',
  -- HQ's review of what the agent sent. NDA, POS and live are read from their own tables, not copied here.
  review_state      text not null default 'submitted'
                    check (review_state in ('submitted', 'changes_requested', 'verified')),
  review_note       text,
  reviewed_by       uuid references team_members (id) on delete set null,
  reviewed_at       timestamptz,
  -- Set once, the first time the owner signs in with owner_email after HQ verified the restaurant. Removing the
  -- owner later sticks: they aren't linked again.
  owner_user_id     uuid references auth.users (id) on delete set null,
  owner_linked_at   timestamptz,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);
create index if not exists restaurant_onboarding_agent_idx on restaurant_onboarding (onboarded_by, created_at desc);
create index if not exists restaurant_onboarding_owner_idx on restaurant_onboarding (owner_email);

-- ----------------------------------------------------------------------- NDAs --

create table if not exists nda_templates (
  id          uuid primary key default gen_random_uuid(),
  version     int not null unique check (version > 0),
  title       text not null,
  body        text not null,
  change_note text not null default '',
  created_by  uuid references team_members (id) on delete set null,
  created_at  timestamptz not null default now()
);

create table if not exists restaurant_ndas (
  id                uuid primary key default gen_random_uuid(),
  restaurant_id     uuid not null references restaurants (id) on delete cascade,
  version           int not null check (version > 0),
  title             text not null,
  body              text not null,
  body_sha256       text not null,
  template_version  int,
  change_note       text not null default '',
  -- pending: waiting for the owner. signed: the owner signed it. withdrawn: HQ replaced or pulled it unsigned.
  status            text not null default 'pending' check (status in ('pending', 'signed', 'withdrawn')),
  sent_by           uuid references team_members (id) on delete set null,
  sent_at           timestamptz not null default now(),
  signer_name       text,
  signature_style   text check (signature_style in ('great_vibes', 'allura', 'dancing_script')),
  signed_by_user    uuid references auth.users (id) on delete set null,
  signed_email      text,
  signed_ip         text,
  signed_user_agent text,
  signed_at         timestamptz,
  withdrawn_at      timestamptz,
  unique (restaurant_id, version),
  check ((status = 'signed') = (signed_at is not null)),
  check (status <> 'signed' or (signer_name is not null and signature_style is not null))
);
create unique index if not exists restaurant_ndas_one_pending on restaurant_ndas (restaurant_id) where status = 'pending';
create index if not exists restaurant_ndas_restaurant_idx on restaurant_ndas (restaurant_id, version desc);

-- What was sent can't change, a signature is written once, and only pending -> signed / withdrawn moves are allowed.
create or replace function restaurant_ndas_freeze() returns trigger
language plpgsql set search_path = public as $$
begin
  if (new.restaurant_id, new.version, new.title, new.body, new.body_sha256, new.sent_at)
     is distinct from (old.restaurant_id, old.version, old.title, old.body, old.body_sha256, old.sent_at) then
    raise exception 'NDA_FROZEN: a sent NDA cannot be edited; send a new version instead';
  end if;
  if old.status <> 'pending' and new.status is distinct from old.status then
    raise exception 'NDA_FROZEN: this NDA is already %', old.status;
  end if;
  if old.signed_at is not null and (new.signer_name, new.signature_style, new.signed_at, new.signed_by_user)
     is distinct from (old.signer_name, old.signature_style, old.signed_at, old.signed_by_user) then
    raise exception 'NDA_FROZEN: a signature cannot be changed';
  end if;
  return new;
end $$;

drop trigger if exists restaurant_ndas_freeze on restaurant_ndas;
create trigger restaurant_ndas_freeze before update on restaurant_ndas
  for each row execute function restaurant_ndas_freeze();

-- ------------------------------------------------------------------ live gate --

create or replace function restaurants_live_gate() returns trigger
language plpgsql set search_path = public as $$
begin
  if new.status = 'live' and (tg_op = 'INSERT' or old.status is distinct from 'live') then
    if not exists (select 1 from restaurant_ndas where restaurant_id = new.id and status = 'signed') then
      raise exception 'NDA_NOT_SIGNED: % can go live once its owner has signed the NDA', new.name;
    end if;
  end if;
  return new;
end $$;

drop trigger if exists restaurants_live_gate on restaurants;
create trigger restaurants_live_gate before insert or update of status on restaurants
  for each row execute function restaurants_live_gate();

-- Self sign-ups (create_restaurant) and every other new restaurant start as draft until their NDA is signed.
alter table restaurants alter column status set default 'draft';

-- ------------------------------------------------------------------- access --

alter table team_members          enable row level security;
alter table restaurant_onboarding enable row level security;
alter table nda_templates         enable row level security;
alter table restaurant_ndas       enable row level security;
revoke all on team_members, restaurant_onboarding, nda_templates, restaurant_ndas from anon, authenticated;

-- ------------------------------------------------------------- first template --

-- A placeholder until the real NDA text is in: HQ replaces it from the NDA page (that saves version 2).
insert into nda_templates (version, title, body, change_note)
select 1, 'Non-Disclosure Agreement',
$nda$This Non-Disclosure Agreement is made on {{date}} between Sarthi AI ("Sarthi") and {{restaurant_name}}, {{city}} ("the Restaurant"), represented by {{owner_name}}.

PLACEHOLDER TEXT: Sarthi HQ will replace this with the real agreement before sending it.

1. Confidential information
Each side may share information with the other that is not public, such as menus, prices, order and customer data, and how Sarthi's product works. Each side keeps the other's information confidential.

2. Use
Each side uses the other's information only to set up and run the Sarthi service for the Restaurant.

3. Duration
This agreement lasts while the Restaurant uses Sarthi, and for two years after.

Signed for the Restaurant by its owner or an authorised person.$nda$,
'First version (placeholder)'
where not exists (select 1 from nda_templates);

commit;
