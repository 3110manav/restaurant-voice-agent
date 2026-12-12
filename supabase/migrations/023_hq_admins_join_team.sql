-- Existing Sarthi HQ admins (platform_admins, migration 019) become admins of the Sarthi team (migration 022).
--
-- Why: after 022 the onboarding pages (/team, /admin/onboarding) let in only active team admins, and team_members
-- starts empty, so on a fresh database nobody could open them without a manual insert or the `python -m app.team
-- add` CLI. HQ admins are the people who should run onboarding, so they are carried over here once.
--
-- Run after 022. Data only; safe to re-run (anyone already on the team, by email or by login, is left as is).
-- Undo for one person: switch them off on the Team page, or `delete from team_members where email = '...'`.

begin;

insert into team_members (email, name, role, active, user_id)
select
  lower(btrim(u.email)),
  case
    when length(btrim(coalesce(u.raw_user_meta_data ->> 'full_name', u.raw_user_meta_data ->> 'name', ''))) >= 2
      then left(btrim(coalesce(u.raw_user_meta_data ->> 'full_name', u.raw_user_meta_data ->> 'name')), 80)
    else 'HQ admin'
  end,
  'admin',
  true,
  u.id
from platform_admins p
join auth.users u on u.id = p.user_id
where u.email is not null
  and not exists (
    select 1 from team_members t where t.user_id = u.id or t.email = lower(btrim(u.email))
  );

commit;
