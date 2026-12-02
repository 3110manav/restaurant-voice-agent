-- POS menu sync (Petpooja phase 1): the POS is the source of truth for WHAT is on the menu and whether it can be
-- ordered right now; Sarthi owns HOW a dish is described (short/long description, ingredients, tags, embeddings).
--
-- The importer only ever writes the POS-owned columns of `dishes` (name, price, category, veg, availability,
-- pos_item_id, sort order, pos_data) and never the descriptive ones, so a menu push can't undo our enrichment.
--
-- ADDITIVE ONLY: new tables and new nullable/defaulted columns. Safe to re-run.
-- Rollback: supabase/rollback/017_pos_menu_down.sql

begin;

-- ------------------------------------------------------------------ dishes ----

-- Item details the POS needs back on an order: tax ids, tax-inclusive, GST liability, packing charge,
-- add-on rules, order types. Read by the order relay; never shown to guests.
alter table dishes add column if not exists pos_data jsonb not null default '{}'::jsonb;
-- Out of stock until this time (Petpooja "auto turn on"); a background job switches the dish back on.
alter table dishes add column if not exists back_in_stock_at timestamptz;
create index if not exists dishes_back_in_stock_idx on dishes (back_in_stock_at) where back_in_stock_at is not null;

alter table dish_variants add column if not exists pos_data jsonb not null default '{}'::jsonb;

-- --------------------------------------------------------------- add-ons -----

create table if not exists pos_addon_groups (
  id              uuid primary key default gen_random_uuid(),
  restaurant_id   uuid not null references restaurants (id) on delete cascade,
  pos_group_id    text not null,
  name            text not null,
  sort_order      int not null default 0,
  is_active       boolean not null default true,
  updated_at      timestamptz not null default now(),
  unique (restaurant_id, pos_group_id)
);

create table if not exists pos_addon_items (
  id              uuid primary key default gen_random_uuid(),
  restaurant_id   uuid not null references restaurants (id) on delete cascade,
  group_id        uuid not null references pos_addon_groups (id) on delete cascade,
  pos_addon_id    text not null,
  name            text not null,
  price           numeric(10, 2) not null default 0,
  is_veg          boolean,
  is_available    boolean not null default true,      -- active in the menu AND in stock
  back_in_stock_at timestamptz,
  sort_order      int not null default 0,
  updated_at      timestamptz not null default now(),
  unique (restaurant_id, pos_addon_id)
);
create index if not exists pos_addon_items_group_idx on pos_addon_items (group_id);

-- Which add-on groups a dish (or one of its sizes) offers, with how many may be chosen.
create table if not exists dish_addon_groups (
  dish_id         uuid not null references dishes (id) on delete cascade,
  group_id        uuid not null references pos_addon_groups (id) on delete cascade,
  restaurant_id   uuid not null references restaurants (id) on delete cascade,
  pos_variant_id  text not null default '',            -- '' = the whole dish; else only that size
  min_select      int not null default 0,
  max_select      int not null default 0,
  primary key (dish_id, group_id, pos_variant_id)
);
create index if not exists dish_addon_groups_restaurant_idx on dish_addon_groups (restaurant_id);

-- ------------------------------------------------------------------ taxes ----

create table if not exists pos_taxes (
  id              uuid primary key default gen_random_uuid(),
  restaurant_id   uuid not null references restaurants (id) on delete cascade,
  pos_tax_id      text not null,
  name            text not null,                       -- CGST, SGST, ...
  rate            numeric(10, 4) not null default 0,
  is_percentage   boolean not null default true,
  order_types     text[] not null default '{}',        -- Petpooja codes: 1 delivery, 2 pick up, 3 dine in
  is_active       boolean not null default true,
  raw             jsonb not null default '{}'::jsonb,  -- the whole tax object, for anything not mapped yet
  updated_at      timestamptz not null default now(),
  unique (restaurant_id, pos_tax_id)
);

-- -------------------------------------------------------- integration state --

alter table pos_integrations add column if not exists menu_meta jsonb not null default '{}'::jsonb;
  -- restaurant-level charges (packing, delivery, service), discounts and order types from the last menu
alter table pos_integrations add column if not exists store_open boolean not null default true;
alter table pos_integrations add column if not exists store_reopens_at timestamptz;
alter table pos_integrations add column if not exists store_closed_reason text;
alter table pos_integrations add column if not exists menu_sync_state text not null default 'idle'
  check (menu_sync_state in ('idle', 'running', 'failed'));

-- Every call Petpooja makes to us (and every menu we fetch), with what we did about it. The debugging trail.
create table if not exists pos_webhook_log (
  id              uuid primary key default gen_random_uuid(),
  integration_id  uuid references pos_integrations (id) on delete cascade,
  provider        text not null,
  kind            text not null,                       -- pushmenu, fetchmenu, item_stock, store_status, ...
  pos_restaurant_id text,
  payload         jsonb,
  outcome         text not null default 'received',    -- received, applied, rejected, failed
  detail          text,
  created_at      timestamptz not null default now()
);
create index if not exists pos_webhook_log_idx on pos_webhook_log (integration_id, created_at desc);

-- ------------------------------------------------------------- access rules --

alter table pos_addon_groups  enable row level security;
alter table pos_addon_items   enable row level security;
alter table dish_addon_groups enable row level security;
alter table pos_taxes         enable row level security;
alter table pos_webhook_log   enable row level security;
revoke all on pos_addon_groups, pos_addon_items, dish_addon_groups, pos_taxes, pos_webhook_log from anon, authenticated;

commit;
