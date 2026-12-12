-- Undoes 025: restaurants get every order on WhatsApp again, as before it.
alter table phone_stores drop column if exists owner_order_updates;
