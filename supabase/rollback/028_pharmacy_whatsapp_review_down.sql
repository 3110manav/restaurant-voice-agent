begin;

drop index if exists orders_pending_review_idx;
alter table orders drop column if exists review_note;
alter table orders drop column if exists reviewed_at;
alter table orders drop column if exists eta;
alter table orders drop column if exists rx_media;
drop table if exists rx_drafts;

commit;
