-- Undo 019_platform_admins.sql: nobody has HQ access any more; the access log goes too.
begin;
drop table if exists hq_access_log;
drop table if exists platform_admins;
commit;
