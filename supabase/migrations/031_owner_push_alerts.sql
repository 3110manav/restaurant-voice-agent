-- Order alarms on the owner's phone when the dashboard isn't open (app/owner_push.py). A browser or Home-Screen app
-- that said yes to notifications leaves its Web Push address here, per restaurant; new orders and food-ready timers
-- of restaurants without a POS are pushed to it.
create table if not exists push_subscriptions (
  id uuid primary key default gen_random_uuid(),
  restaurant_id uuid not null references restaurants(id) on delete cascade,
  user_id uuid not null,
  endpoint text not null,
  p256dh text not null,
  auth text not null,
  user_agent text,
  created_at timestamptz not null default now(),
  last_ok_at timestamptz,
  failures int not null default 0,
  unique (restaurant_id, endpoint)
);
create index if not exists push_subscriptions_restaurant on push_subscriptions (restaurant_id);

-- What was pushed for each order, so a new order is repeated every 30 seconds (not every loop) and a food-ready
-- time (or the end of a snooze) is pushed once.
create table if not exists order_alarm_pushes (
  order_id uuid primary key references orders(id) on delete cascade,
  new_pushed_at timestamptz,
  new_pushes int not null default 0,
  ready_pushed_for text
);

-- Only the backend (service role) reads and writes these.
alter table push_subscriptions enable row level security;
alter table order_alarm_pushes enable row level security;
