-- 004_a_live_escalation: telling the DISCOM and the operator what they need to know, when they need to know it,
-- and not losing it (work plan A5 follow-up; docs/live_mode.md).
--
-- webhook_delivery  a durable outbox for every push to the DISCOM's (or the operator's) own system. A row is written in the
--                   same transaction as the thing it announces, so a crash cannot lose one; a worker (cloud/scheduler.py)
--                   delivers it with retries over hours, one per subject at a time and in order, and the row keeps the
--                   outcome. The receiver can drop a repeat by idempotency_key.
-- shedding_notice   a DISCOM load-shedding schedule, posted to the cloud and pulled by the gateway (which acknowledges it),
--                   so a notice is not lost to a link that is down at the moment it is issued.
-- gateway_heartbeat the last sign of life of each gateway, and ops_alarm the alarm raised when it goes quiet.
-- recommendation.raised_at / updated_at  when LEO raised it and last changed it (how much notice the DISCOM got).

CREATE TABLE IF NOT EXISTS webhook_delivery (
  id              BIGSERIAL PRIMARY KEY,
  channel         TEXT NOT NULL CHECK (channel IN ('discom', 'ops')),
  idempotency_key TEXT NOT NULL UNIQUE,
  event           TEXT NOT NULL,
  run_id          TEXT,
  subject         TEXT NOT NULL,
  url             TEXT NOT NULL,
  body            JSONB NOT NULL,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  status          TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'delivered', 'failed')),
  attempts        INT NOT NULL DEFAULT 0,
  next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_error      TEXT,
  delivered_at    TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS webhook_delivery_due ON webhook_delivery (status, next_attempt_at);
CREATE INDEX IF NOT EXISTS webhook_delivery_subject ON webhook_delivery (channel, subject, id);

CREATE TABLE IF NOT EXISTS shedding_notice (
  id             BIGSERIAL PRIMARY KEY,
  dt_id          TEXT NOT NULL,
  notice_ts      TIMESTAMPTZ NOT NULL,
  start_ts       TIMESTAMPTZ NOT NULL,
  end_ts         TIMESTAMPTZ NOT NULL,
  reason         TEXT NOT NULL DEFAULT '',
  source         TEXT NOT NULL CHECK (source IN ('discom_api', 'operator')),
  entered_by     TEXT,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  cancelled_at   TIMESTAMPTZ,
  gateway_id     TEXT,
  acked_at       TIMESTAMPTZ,
  cancel_acked_at TIMESTAMPTZ,
  CHECK (end_ts > start_ts)
);
CREATE INDEX IF NOT EXISTS shedding_notice_open ON shedding_notice (dt_id, end_ts);

CREATE TABLE IF NOT EXISTS gateway_heartbeat (
  gateway_id   TEXT PRIMARY KEY,
  ts           TIMESTAMPTZ NOT NULL,
  received_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  run_id       TEXT,
  mode         TEXT,
  rows_waiting INT,
  halted       BOOLEAN,
  detail       JSONB NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS ops_alarm (
  id         BIGSERIAL PRIMARY KEY,
  kind       TEXT NOT NULL,
  subject    TEXT NOT NULL,
  raised_at  TIMESTAMPTZ NOT NULL,
  cleared_at TIMESTAMPTZ,
  detail     JSONB NOT NULL DEFAULT '{}'
);
CREATE UNIQUE INDEX IF NOT EXISTS ops_alarm_one_open ON ops_alarm (kind, subject) WHERE cleared_at IS NULL;

ALTER TABLE recommendation ADD COLUMN IF NOT EXISTS raised_at TIMESTAMPTZ;
ALTER TABLE recommendation ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;
