-- The restaurant agent is called Arjun (was Kabir): the default for new restaurants, and every restaurant and phone
-- store still on the old default. A restaurant that chose another name keeps it.
--
-- Safe to re-run. Rollback: supabase/rollback/026_agent_name_arjun_down.sql

begin;

alter table restaurants alter column agent_name set default 'Arjun';
update restaurants set agent_name = 'Arjun' where agent_name = 'Kabir';
update phone_stores set agent_name = 'Arjun' where agent_name = 'Kabir';

commit;
