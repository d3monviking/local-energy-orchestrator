-- 007_a_plan_controls: what the gateway's live control needs from the day-ahead plan beyond the setpoints.
--
-- The final design (gateway/orchestrator/design.py) tilts the live re-solve by the day's IEX prices and holds each
-- phase under its rating on ordinary days; night charging is capped at the rating on the measured load. The cloud
-- planner writes these per interval; the gateway reads them with the approved plan. NULL = not used (plain shave).

ALTER TABLE plan ADD COLUMN IF NOT EXISTS price_shift_kw  DOUBLE PRECISION;   -- kW added to the shave/fill target
ALTER TABLE plan ADD COLUMN IF NOT EXISTS limit_kw        DOUBLE PRECISION;   -- rating guard for the phase
ALTER TABLE plan ADD COLUMN IF NOT EXISTS charge_limit_kw DOUBLE PRECISION;   -- charging never lifts the phase above this
