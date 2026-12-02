-- Undo 017_pos_menu.sql. Dishes, variants and orders stay; only POS add-ons, taxes, logs and POS columns go.
begin;
drop table if exists pos_webhook_log;
drop table if exists dish_addon_groups;
drop table if exists pos_addon_items;
drop table if exists pos_addon_groups;
drop table if exists pos_taxes;
alter table pos_integrations drop column if exists menu_meta, drop column if exists store_open,
  drop column if exists store_reopens_at, drop column if exists store_closed_reason, drop column if exists menu_sync_state;
alter table dish_variants drop column if exists pos_data;
alter table dishes drop column if exists pos_data, drop column if exists back_in_stock_at;
commit;
