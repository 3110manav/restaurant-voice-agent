-- Undoes 026's default. Renamed rows can't be told apart from restaurants that chose "Arjun", so they stay.
alter table restaurants alter column agent_name set default 'Kabir';
