-- When a menu category is served (breakfast 07:00-11:30, lunch 12:00-15:30), for restaurants without a POS: the phone
-- agent sells its dishes only inside these windows, in India time (app/menu/timings.py). Null or [] = all day.
-- Each window: {"from": "07:00", "to": "11:30", "days": [0..6]} with 0 = Monday; no "days" = every day.
-- A window may run past midnight ({"from": "22:00", "to": "02:00"}).
alter table menu_categories add column if not exists serve_times jsonb;
alter table menu_categories add constraint menu_categories_serve_times_is_list
  check (serve_times is null or jsonb_typeof(serve_times) = 'array');
