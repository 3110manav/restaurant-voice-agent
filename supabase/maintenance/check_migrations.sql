-- Which migrations a database has, by an object each one creates. Read-only: safe to run on production.
-- Run in the Supabase SQL editor of the project to check; "missing" rows are the migrations still to run, in order.
with marker(migration, tbl, col) as (values
  ('001_multi_restaurant',            'restaurants',          null),
  ('002_phone_ordering',              'phone_stores',         null),
  ('002_stores_customers',            'customers',            null),
  ('003_table_pilot',                 'restaurants',          'theme_mode'),
  ('003_whatsapp',                    'store_channels',       null),
  ('005_conversation_turns',          'conversation_turns',   null),
  ('006_pairings',                    'dishes',               'pairs_with'),
  ('007_owner_promotions',            'restaurants',          'suggest_pairings'),
  ('008_call_orders',                 'orders',               'special_requests'),
  ('009_carts',                       'carts',                null),
  ('010_agent_rules',                 'restaurants',          'agent_rules'),
  ('011_opening_hours',               'phone_stores',         'opening_hours'),
  ('012_support_tickets',             'requests',             'customer_phone'),
  ('013_pos_integrations',            'pos_integrations',     null),
  ('014_store_numbers',               'store_numbers',        null),
  ('015_ticket_actions',              'requests',             'activity'),
  ('016_samvaad_starts',              'samvaad_starts',       null),
  ('017_pos_menu',                    'pos_integrations',     'menu_meta'),
  ('018_pos_orders',                  'orders',               'pos_meta'),
  ('019_platform_admins',             'platform_admins',      null),
  ('020_payment_mode',                'orders',               'payment_mode'),
  ('021_call_cost',                   'call_pricing',         null),
  ('022_team_onboarding_nda',         'restaurant_onboarding',null),
  ('023_onboarding_hq_and_petpooja',  'restaurant_onboarding','uses_petpooja'),
  ('024_dish_sold_on_calls',          'dishes',               'sold_on_calls'),
  ('025_owner_order_updates',         'phone_stores',         'owner_order_updates'),
  ('027_team_whatsapp',               'phone_stores',         'team_whatsapp'),
  ('028_pharmacy_whatsapp_review',    'rx_drafts',            null),
  ('029_phone_discount',              'phone_stores',         'discount_mode')
)
select m.migration,
       case when exists (
         select 1 from information_schema.columns c
         where c.table_schema = 'public' and c.table_name = m.tbl and (m.col is null or c.column_name = m.col)
       ) then 'done' else 'MISSING' end as state
from marker m
union all
select '026_agent_name_arjun',
       case when (select column_default from information_schema.columns
                  where table_schema = 'public' and table_name = 'restaurants' and column_name = 'agent_name') like '%Arjun%'
            then 'done' else 'MISSING' end
order by 1;
