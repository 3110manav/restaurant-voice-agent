-- Undoes 024: every dish is offered on calls again (stock from the POS still applies).
alter table dishes drop column if exists sold_on_calls;
