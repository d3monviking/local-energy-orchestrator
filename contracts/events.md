# Events and messaging

Two contracts between the Grid & DISCOM stream (producer of events) and the Household stream (alerts and messages).

**Status: draft, to be agreed on Day 0.** After that, changes need both owners' agreement.

---

## C-1 Event kinds (`event` table)

Every notable thing that happens in a run is one row in `event` (`contracts/ddl.sql`): `run_id, ts, kind, scope, source, payload`.

- `scope` is `upstream`, `phase:R|Y|B`, `local:<bus_id>`, or `all`.
- **Producers may add kinds** (via a migration that extends `event_kind_t`) **and may add payload fields. They may never rename or remove either.** Consumers ignore unknown fields.

| kind | source | scope | payload | Alert to households? |
|---|---|---|---|---|
| `load_shedding_notice` | `discom` | `upstream` | `scheduled_start, scheduled_end, reason, reserve_soc{R,Y,B}` | **yes**: all homes, "power cut from … to …" |
| `power_fail` | `sensor` | `phase:X` | `sensor_id, placement, last_voltage_v` | no (raw sensor event) |
| `grid_loss` | `gateway` | `upstream` / `phase:X` | `cause` (`upstream_fault`, `phase_fault`, `load_shedding`), `detected_by[]`, `expected_end` | **yes**: homes on affected phases, "power cut, expected back ~…"; backup premises: "on backup" |
| `backup_start` | `gateway` | as above | `n_premises, total_kw, premises[{household_id, phase, priority, limit_a}], soc_at_loss, available_kwh_by_phase` | **yes**: backup premises, their limit |
| `restore` | `gateway` | as above | `batch, household_ids[]` | **yes**: those premises, "back on the grid" |
| `grid_return` | `gateway` | as above | `cause` | **yes**: affected homes, "power is back" |
| `backup_end` | `gateway` | as above | — | no |
| `overload_trip` | `sim` | `phase:X` | `max_loading_pct` | **yes**: homes on that phase (fuse trip = local outage) |
| `dr_event_start` / `dr_event_end` | `dr_engine` | `phase:X` | `event_id, n_sent, n_accepted` | no (offers are messages of their own) |
| `dr_auto_shift` | `leo` | `all` | `pump_homes, pump_kwh, pump_slot_ist` | **yes**: enrolled pump homes, "pump runs at … today" |
| `dr_auto_ac` | `leo` | `all` | `ac_homes, ac_kw, ac_kwh, ac_payment_rs` | **yes**: enrolled AC homes, "AC event …, tap to override" |
| `plan_drafted` *(new, A1)* | `gateway` | `all` | `plan_date, run_id` | no (operator only) |
| `plan_approved` *(new, A1)* | `operator` | `all` | `plan_date, approved_by` | no |
| `alert_sent` | — | — | — | **deprecated**: replaced by the `message` table (C-4). Existing recordings keep it until re-recorded. |
| `citizen_report` | `citizen` | `local:<bus>` | free text | reserved (household reports a problem) |

All times are UTC ISO 8601 in storage and the API. The apps show IST.

---

## C-4 Messaging: `cloud.messaging.notify`

**Status: built (B1a).** Nothing writes to the SMS service or an alert table directly. Every message to a household goes through one call, owned by the Household stream:

```python
from cloud.messaging import notify

ids = notify(
    conn,                        # psycopg2 connection; notify COMMITS it (a sent SMS must stay recorded)
    run_id="load_shedding",
    audience="all",              # "all" | "phase:R|Y|B" | "backup_premises" | ["HH-012", "HH-103"]
    kind="load_shedding_notice", # template key, see below
    payload={"start": ..., "end": ...},   # template fields; per-household extras under "per_household": {hh_id: {...}}
    at=ts,                       # simulated time of sending (timezone-aware), NOT wall-clock
    channels=("sms", "app"),     # default both; "ivr" reserved (raises NotImplementedError)
    dedupe_key="event-1234",     # optional: same key + household + channel is sent at most once per run
)                                # -> ids of the message rows created
```

What it does:
1. Resolves the audience to households.
2. Renders each household's text in its language (`household.lang`, `en` or `kn`, default `kn`). Every text is rendered before anything is sent, so a bad template fails before the first SMS leaves.
3. Stores one `message` row per household per channel (migration `001_b_message.sql`).
4. Sends SMS through the SMS service (`SMS_URL`). A failed send is stored as `delivered = false` with `error`, never as sent; once the service is unreachable, the rest of that call isn't retried one by one.

`app` rows are the household's in-app alert feed.

### Templates and their fields (`cloud/message_templates.py`)

| kind | fields | typical audience |
|---|---|---|
| `load_shedding_notice` | `start, end` | `all` |
| `load_shedding_cancelled` | `start, end` | `all` |
| `grid_loss` | `expected_end` (optional), `planned` (bool) | affected phase(s) or `all` |
| `backup_start` | `limit_a, limit_kw` (per premise, via `per_household`) | `backup_premises` |
| `restore` | — | the premises in that restore batch |
| `grid_return` | — | affected phase(s) or `all` |
| `overload_trip` | — | the tripped phase |
| `dr_auto_shift` | `slot_ist` (decimal IST hour) | the shifted pump homes |
| `dr_auto_ac` | `start, end, payment_rs` | the AC homes in the event |
| `dr_offer` | `start, end, level_rs` (0 = appeal, no payment) | each offered household |

Times are shown in IST. "Today" / "tomorrow" are relative to `at`. English stays within one 160-character SMS; Kannada runs 1–3 segments.

### Event → alert job: `cloud/alerts.py` (B1b)

**Status: built.** Producers (gateway, simulator) only write `event` rows; this job decides who hears what and sends through `notify` with `dedupe_key = "event-<id>"`, so it is safe to run repeatedly:

```bash
POSTGRES_PORT=5433 python -m cloud.alerts --all            # after recording
POSTGRES_PORT=5433 python -m cloud.alerts --all --follow   # keep polling
```

| event kind | who | sent at (simulated) |
|---|---|---|
| `load_shedding_notice` | everyone | the event (the notice) |
| `load_shedding_cancelled` (not an event: `shedding_notice.cancelled_at`, matched to the run's notice by start and end) | everyone | `cancelled_at`; dedupe key `notice-cancel-<notice id>` |
| `grid_loss` | event scope, **minus** backup premises in a `backup_start` at the same moment | the event |
| `backup_start` | each premise in `payload.premises`; limit = `allocated_kw` (0 → "backup not available for you now") | the event |
| `restore` | `payload.household_ids` | the event |
| `grid_return` | event scope, **minus** premises restored within the next hour (they hear `restore` instead) | the event |
| `overload_trip` | event scope | the event |
| `dr_auto_shift` | `payload.pump_homes` | the event (23:30 IST the night before: "tomorrow") |
| `dr_auto_ac` | `payload.ac_homes` | **3 h before** the window, ahead of the 2 h pre-cool, so homes can reply STOP |

Scopes: `upstream` / `all` → everyone, `phase:X` → that phase, `local:<bus>` → that bus. Other kinds (`power_fail`, `backup_end`, `dr_event_start/end`, `citizen_report`, `alert_sent`) are not sent to households.

**DR offers** are sent by the DR engine itself (`cloud/dr_engine/selection.run_dr_event`) through `notify` (kind `dr_offer`, dedupe key `offer-<event_id>`), at `window_start − hours_notice`. `dr_offer.sent_at` is set only when the SMS was delivered. Re-running an event that already has offer rows (a partial `sim.loop` recording does) messages nobody new, so the holdout is never offered. The alert job also gives every offer recorded as sent its message, which covers runs whose offers `sim/loop.py` copies from `normal`. It repairs pre-B1b offers whose `sent_at` was the SMS mock's wall clock to `window_start − 20 h`.

**Replies:** `cloud.messaging.record_reply(conn, run_id, household_id, dedupe_key, reply, at)` stores a YES/STOP on the message. Acting on it (accept the offer, override the event) is the household API's job (B2).

**SMS replies:** the SMS provider forwards each reply to `POST /api/sms/inbound` (like a gateway webhook; the mock does it when `INBOUND_URL` is set, as in docker-compose). It is matched to the SMS it answers by our message id, which `notify` sends to the provider as `meta.message_id`. Then it is acted on with the app's rules:
- **YES** on a DR offer accepts it; **NO** or **STOP** declines it.
- **STOP** or **NO** on an automated AC or pump event opts out (`dr_override.channel = 'sms'`).
- Any other text is only stored on the message.

Kannada replies (ಹೌದು, ಇಲ್ಲ / ಬೇಡ, ನಿಲ್ಲಿಸಿ) count as YES, NO and STOP. The mock's `POST /messages/{id}/reply` takes an optional simulated `at`, as `/send` takes `sent_at`.

---

## Gateway offline operation (A7)

The gateway controls the batteries without the cloud. Everything it records (sensor readings, battery
telemetry, dispatch, premise meters, mode transitions, events) is written first to a local SQLite file
(`gateway/store.py`, path `GATEWAY_BUFFER_PATH`) and copied to the cloud database by a separate thread. Control
never reads or writes the cloud while a day is running.

- **Delivery:** in order, oldest first, in batches; a batch is deleted locally only after the cloud has committed
  it. At-least-once, and every insert skips a row the cloud already has (events are matched on their content),
  so retries never duplicate. A row the cloud rejects for good (a constraint) is parked in the `dead` table
  and does not hold up the rest.
- **Row timing:** rows reach the cloud late after an outage, but they carry their original timestamps, so
  every `ts` / `ts_end` is the time the thing happened. The cloud's own `event.id` reflects arrival order,
  so always order events by `ts`.
- **Starting a day offline:** the registry, the approved plan and its forecast are cached on the gateway
  each time a day starts with the link up. A gateway that restarts during an outage starts the day from that
  cache (`started_from_cache: true`). A day it never saw with the link up cannot start (503). Only an
  approved plan is ever cached.
- **`GET /state` → `cloud`:** `link_up`, `reachable`, `rows_waiting`, `oldest_waiting_s`, `rows_delivered`,
  `rows_rejected`, `last_error`.
- **`POST /link {"up": false|true}`:** demo and test switch that simulates a cut link; a real outage
  (Postgres or network down) behaves the same. `python -m sim.loop --offline` records the peak day as run
  `offline` with the link cut 18:00–21:30 IST; its dispatch is identical to `normal`.
- **Stopping a run** waits up to `GATEWAY_STOP_DRAIN_S` (30 s) for the queue to empty; with the link still
  down it returns `cloud_rows_pending` and delivery continues when the link returns.
- **Late and out-of-order reports (gateway):** for "is the supply present", the newest timestamp wins per
  sensor (`gateway/ingest.py: SupplyClock`). A `power_fail`, `power_restore` or uplink older than what the gateway
  already holds for that sensor is still recorded, but does not change the controller's view. `GET /state`
  shows `stale_supply_reports_ignored`. Readings older than or equal to the last accepted one are dropped
  (`duplicate_or_stale`).
- **Buffer cap:** `GATEWAY_BUFFER_MAX_ROWS` (default 500,000). Past it, the oldest `sensor_reading` and
  `battery_telemetry` rows are shed (logged, counted in `/state` `cloud.rows_dropped_buffer_full`); events,
  dispatch, mode transitions and backup meters are never dropped.

### Restart, clock skew and withdrawn plans (gateway)

- **Restart mid-day:** after every clock tick, before it is acknowledged, the gateway saves a checkpoint to its
  disk (controller state, the interval in progress, what the sensors last reported). A restarted gateway takes
  the day back over from it (`GATEWAY_RESUME_MAX_AGE_H`, default 6 h) and reconnects to the inverters and meters
  without commanding them; they kept running on their last setpoint and watchdog. It works with the cloud
  unreachable. A message that arrived between the last tick and the crash is lost, so that interval's CT reading
  falls back to the forecast. `POST /admin/simulate_restart` does this on demand; `/runs/stop` clears the checkpoint.
- **Sensor clock skew:** an uplink or event stamped more than 20 minutes ahead of the gateway's own time (the last
  clock tick) is rejected as `future_timestamp`. Without this, one far-future `batch_end` would make every later,
  correct reading look stale and silence that sensor. The gateway's own time comes from the clock service; on a
  real box that is its RTC/NTP.
- **Plan withdrawn or rejected after the day started:** while the link is up the gateway re-checks every
  `GATEWAY_PLAN_CHECK_S` (5 s) that the plan it is executing is still approved. If not, it stops: batteries are held
  at 0 kW (a phase already on backup keeps its island), a `mode_transition` to `idle` with reason
  "plan approval withdrawn" is recorded, and `/state` shows `halted`. If the plan is approved again it resumes
  from the plan. Offline, it cannot know, so a day may only be started from cached data up to
  `GATEWAY_CACHE_MAX_AGE_H` (48 h) old; an older cache is refused (503).

### Fault tolerance: what was injected and what the gateway does (A7)

Each row below was tested by actually causing the fault (live stack, or unit tests with the real classes).

| Fault | What happens |
|---|---|
| Cloud link cut / Postgres stopped | Control continues; rows queue on disk; delivered in order afterwards, exactly once |
| Postgres frozen (accepts nothing, answers nothing) | Control continues; a delivery stuck mid-query is abandoned after `GATEWAY_FLUSH_TIMEOUT_S` (60 s) and retried |
| Database connections killed repeatedly during delivery | Every row arrives exactly once (inserts are repeat-safe) |
| Gateway process killed (SIGKILL), cloud also down | Restarts, resumes the day from its checkpoint, keeps its unsent rows, delivers them later |
| Local disk file corrupt at start | Set aside as `*.corrupt-<time>` (kept), readable rows salvaged, a fresh file started; the gateway still runs |
| Local disk full or failing while running | Rows are kept in memory (bounded, telemetry shed first) and still delivered; a corrupt file is replaced in place; `/state` counts the failures |
| Inverters unreachable | Ticks still acknowledged within ~1 s (a device that stops answering is not retried for 5 s); the controller still reacts to outages the sensors see; no telemetry or dispatch row is invented for the blind interval |
| Backup meters unreachable | Same: ticks acknowledged, outage handling continues |
| MQTT broker restarts | The gateway reconnects and resubscribes by itself |
| Gateway down while sensors publish (QoS 1) | The broker holds the messages for its persistent session; delivered in order on return (`contracts/mosquitto.conf`: queue 100,000) |
| Junk, floods, unknown devices on every topic | Rejected and counted; still ticking |
| Clock ticks missing for hours | The gap is recorded as a gap (no dispatch row); it is never booked as one long interval of the last reading |
| Late, duplicated or out-of-order sensor reports | Newest timestamp wins; a sensor clock ahead of the gateway's is rejected |
| Plan withdrawn or rejected after the day began | Batteries held at 0 kW within ~5 s of the link being up; resumes if approved again; a cut-off gateway cannot know and says so |
| Radio sensors silent (their power, a storm) while the grid fails | The inverters' own wired grid-present reading detects the outage and its end (twice in a row alone, at once with a sensor agreeing); `grid_loss.detected_by` lists `INV-<phase>` |
| A DISCOM planned cut posted while the gateway's link is cut | The gateway pulls it when the link returns, raises its reserve, confirms it to the cloud; a cancellation stands the reserve down. A cut spanning midnight is carried into the next day without telling households twice |
| The gateway goes silent | The cloud raises an alarm after `LEO_GATEWAY_SILENT_S` (180 s) with what was last known, shows it in the operator console and sends it to `LEO_OPS_WEBHOOK_URL`; cleared when it reports again |
| The system clock steps backwards past the running day (a box booted with a stale time), or the broker replays old clock ticks | The gateway drops that day and starts the one the clock now says; ticks are subscribed at QoS 0 so a down gateway is not handed hours of old ones, while sensor messages (QoS 1) are held for it |

Known limits: a message that reaches the broker but not the gateway before it crashes is delivered again on return only
if it was QoS 1; a sensor battery that dies, a stuck inverter that accepts commands but does not act, and a gateway
whose own clock is wrong are not covered.

### Load-shedding notices pulled from the cloud (gateway side)

`shedding_notice` (migration 004) holds the DISCOM's planned cuts. Every `GATEWAY_PLAN_CHECK_S` while its link is up the gateway
reads those for its transformer that end in the future and that it has not yet dealt with in this run, applies each
(`announce_load_shedding`, `quiet` if the cloud already shows an earlier day's run acknowledged it), and writes `notice_ack` to its
outbox (an idempotent `UPDATE ... acked_at`). A cancelled notice is stood down once (`notice_cancel_ack`). The direct
`POST /notices/load_shedding` on the gateway still exists for the demo's recording script.

### Heartbeat

Every `GATEWAY_HEARTBEAT_S` (60 s) the gateway upserts `gateway_heartbeat` directly (not through the outbox: only the latest matters).
`cloud/ops.py` measures silence on the database's own clock.
