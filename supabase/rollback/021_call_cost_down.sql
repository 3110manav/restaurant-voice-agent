-- Undo 021_call_cost.sql: calls lose their stored cost and the rates table goes.
begin;
alter table phone_calls
  drop column if exists pricing,
  drop column if exists total_cost,
  drop column if exists telephony_cost,
  drop column if exists telephony_pulses,
  drop column if exists agent_cost,
  drop column if exists billed_minutes,
  drop column if exists call_seconds,
  drop column if exists channel;
drop table if exists call_pricing;
commit;
