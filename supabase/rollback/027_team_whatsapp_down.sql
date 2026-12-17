-- Undoes 027: a guest who asks for the restaurant team is given the owner's number again. The saved numbers are lost.
alter table phone_stores drop column if exists team_whatsapp;
