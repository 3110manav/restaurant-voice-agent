-- Undoes 023's column. HQ admins it added to the team stay (switch them off on the Team page if needed).
alter table restaurant_onboarding drop column if exists uses_petpooja;
