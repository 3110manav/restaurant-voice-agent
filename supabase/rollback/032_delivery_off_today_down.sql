begin;

alter table phone_stores drop column if exists delivery_off_on;

commit;
