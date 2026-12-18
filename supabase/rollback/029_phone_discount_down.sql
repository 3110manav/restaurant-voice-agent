begin;

alter table phone_stores drop constraint if exists phone_stores_discount_percent;
alter table phone_stores drop constraint if exists phone_stores_discount_mode;
alter table phone_stores drop column if exists discount_percent;
alter table phone_stores drop column if exists discount_mode;

commit;
