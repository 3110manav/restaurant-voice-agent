-- Onboarding, as it runs for real (follows 022):
--
-- 1. restaurant_onboarding.uses_petpooja: whether the restaurant runs Petpooja, kept apart from its Petpooja ID.
--    Petpooja issues a restaurant's code and keys to HQ only after the NDA, so the field agent usually has no ID to
--    enter; "uses Petpooja, no ID yet" must not read as "doesn't use Petpooja". Rows from before this are set from
--    what they had (an ID meant Petpooja).
-- 2. Existing Sarthi HQ admins (platform_admins, migration 019) become admins of the Sarthi team (022). After 022 the
--    onboarding pages (/team, /admin/onboarding) let in only team admins and team_members starts empty, so nobody
--    could open them without a manual insert. Anyone already on the team (by email or login) is left as is.
--
-- ADDITIVE ONLY. Safe to re-run. Rollback: supabase/rollback/023_onboarding_hq_and_petpooja_later_down.sql

begin;

alter table restaurant_onboarding add column if not exists uses_petpooja boolean;
update restaurant_onboarding set uses_petpooja = (pos_restaurant_id is not null) where uses_petpooja is null;
alter table restaurant_onboarding alter column uses_petpooja set default true;
alter table restaurant_onboarding alter column uses_petpooja set not null;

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
