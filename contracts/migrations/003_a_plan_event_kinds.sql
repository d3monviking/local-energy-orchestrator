-- 003_a_plan_event_kinds: the plan-approval loop (work plan A1).
--
-- plan_drafted:  the day-ahead job wrote a draft plan (source 'gateway').
-- plan_approved: the operator approved it in the console (source 'operator').
-- Neither is a household alert (contracts/events.md C-1); they let the
-- operator console and the DISCOM timeline show the approval trail.
--
-- ADD VALUE IF NOT EXISTS is safe to re-run. The new values can't be used
-- until this transaction commits, so no INSERT here.

ALTER TYPE event_kind_t ADD VALUE IF NOT EXISTS 'plan_drafted';
ALTER TYPE event_kind_t ADD VALUE IF NOT EXISTS 'plan_approved';
