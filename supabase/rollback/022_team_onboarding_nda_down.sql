-- Undo 022_team_onboarding_nda.sql: the live gate goes (restaurants can be switched live freely again), new
-- restaurants start live again, and the team, onboarding and NDA tables are dropped with their data.
begin;
drop trigger if exists restaurants_live_gate on restaurants;
drop function if exists restaurants_live_gate();
alter table restaurants alter column status set default 'live';
drop table if exists restaurant_ndas;
drop function if exists restaurant_ndas_freeze();
drop table if exists nda_templates;
drop table if exists restaurant_onboarding;
drop table if exists team_members;
commit;
