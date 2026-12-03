# Household API (C-3)

Served by `cloud/routes/household.py`. Owner: Household stream. Consumers: the Android app (`mobile/`), the web citizen page, and the DISCOM dashboard (read-only aggregates).

**Status: built (B2).** Tests: `tests/test_household_api.py`.

## Conventions

- Base path `/api/household/{household_id}`.
- **Every read takes `run_id`** (which recorded day). The DISCOM/operator side never needs to know a household's run.
- **Every read takes `at`** (ISO 8601 with a timezone, e.g. `2026-04-27T14:00:00Z`), "now" in the replay. The API returns the world *as the household would have known it at that moment*: no alerts from the future, earnings only after the next-morning settlement (09:00 IST the day after), usage only once meter data has arrived (day-late). **If `at` is omitted, everything recorded for the run is returned**, including that settlement and meter data. (Defaulting to the end of the run would show no usage, because the meter data arrives the next day.) A time without a timezone is rejected with 422.
- Writes (`reply`, `override`, `read`) also take `at`: when, in the replay, the household acted.
- Money is in **paise** (integers); energy in kWh; power in kW; times UTC ISO 8601. The app formats for display.
- Language: `Accept-Language: kn` or `en` selects message text where the API returns text.

## Endpoints

### `GET /api/household/{id}/home?run_id&at`
```json
{
  "household_id": "HH-103", "phase": "Y", "lang": "kn",
  "grid": "on",                       // "on" | "outage" | "backup"   (backup = this premise is on the backup circuit now)
  "outage": null,                     // or {"since", "expected_end", "cause", "planned": true}
  "backup": null,                     // {"since", "limit_a", "limit_kw", "drawn_kwh", "current_a", "current_as_of"} until this premise's restore; current_a = the latest 15-min reading, null until the first
  "tonight": {"peak_start": "…", "peak_end": "…", "peak_kw": 153.5, "transformer_kva": 100, "stress": "high"},
  "is_backup_premise": false,
  "next_action": {"kind": "dr_offer", "id": "EVT-…", "title": "…"},    // most relevant thing to do, or null
  "tip": "…"                          // in the Accept-Language (or the household's) language
}
```
- `grid` is `"backup"` from the premise's `backup_start` until its own `restore`, even after the grid has returned for everyone else (`outage` is then null).
- `tonight` is the best 2-hour evening window of the day-ahead forecast. It is null before the forecast is issued (D-1 19:30 IST) and after the peak has passed. `stress` is peak kW / transformer kVA: ≥ 0.9 high, ≥ 0.7 medium.
- `next_action` priority: backup limit, then an open DR offer, then an automated event that can still be overridden.
- `tonight` also has `confidence` (`high` / `medium` / `low`, from the p10–p90 band at the peak relative to p50) and `hourly`: the forecast strip, one entry per full IST hour of the day (06:00–04:00), `{"start", "p10_kw", "p50_kw", "p90_kw", "stress"}`, transformer total.
- `scheduled_cut`: a DISCOM load-shedding notice, `{"notified_at", "start", "end", "reason", "cancelled_at"}`, from the notice until the cut ends; else null. Read from the run's `load_shedding_notice` events and from `shedding_notice` (cuts posted to the cloud). `cancelled_at` is set once the DISCOM has called the cut off (the card stays, marked cancelled, until the cut's end); else null.
- `battery`: the community battery block on this home's phase at `at` (its last dispatch step by then), `{"block_id", "phase", "as_of", "soc_pct", "kwh", "capacity_kwh", "usable_pct", "mode", "state"}` with `state` `charging` / `discharging` / `idle`; `usable_pct` is the share left above the controller's floor. Null for runs without LEO.

### `GET /api/household/{id}/alerts?run_id&at&since`
Alert feed, newest first: rows of the `message` table (contracts/events.md C-4) with `sent_at <= at`.
```json
[{"id": 41, "kind": "dr_offer", "channel": "app", "lang": "en", "body": "…", "sent_at": "…", "read": false,
  "actions": [{"action": "accept", "event_id": "EVT-…"}, {"action": "decline", "event_id": "EVT-…"}]}]
```
- `body` is re-rendered in the `Accept-Language` language when it differs from the household's.
- `actions`: `accept`/`decline` on DR offers, `override` (with `event_id` `AUTO-AC` / `AUTO-PUMP`) on automated events, `ack` otherwise. The app labels them.
- `since` returns only alerts sent after it (for polling).

### `POST /api/household/{id}/alerts/{alert_id}/read?run_id&at`
Marks the alert read at `at` (default: when it was sent).

### `GET /api/household/{id}/offers?run_id&at`
DR offers sent to this household (never the holdout), and the automated events it is enrolled in, oldest window first.
```json
[{"event_id": "EVT-2026-04-27-Y-1745", "kind": "sms_offer", "level_rs": 50, "sent_at": "…",
  "window_start": "…", "window_end": "…", "status": "open", "verified_kwh": null, "paid_paise": null},
 {"event_id": "AUTO-AC", "kind": "ac_event", "level_rs": 75, "sent_at": "…", "window_start": "…", "window_end": "…",
  "status": "scheduled", "overridden_at": null, "can_override": true}]
```
- SMS offers: `status` is `open` → `accepted` | `declined` (by reply) | `expired` (window started without a reply). `verified_kwh` / `paid_paise` appear after settlement. `level_rs` 0 is an appeal (no payment).
- Automated events (`ac_event` → `AUTO-AC`, `pump_shift` → `AUTO-PUMP`, the ledger's `linked_event_id`): `status` is `scheduled` → `active` → `completed`, or `overridden`. `level_rs` is the AC event payment, or the pump fee's daily share (₹100/month ÷ 30). They appear once announced (AC: 3 h before; pump: the night before).

### `POST /api/household/{id}/offers/{event_id}/reply?run_id`
Body `{"accept": true}`. `at` defaults to when the offer was sent. Allowed once, while `status = open`: 404 if this household wasn't offered (or is in the holdout), 409 if already replied, not yet sent, or the window has started. Returns the updated offer. Stores the reply on `dr_offer` (`response`, `responded_at`; an accept also sets `replied`, the settlement flag) and on the offer's messages (`YES` / `NO`). An accepted offer is paid only if settlement verifies a reduction.

### `POST /api/household/{id}/events/{event_id}/override?run_id`
One-tap override of an **automated** AC event or pump shift (`event_id` `AUTO-AC` / `AUTO-PUMP`). `at` defaults to the event's start. Allowed from the announcement until the event ends (409 otherwise; 404 if the household isn't in it). Repeating it is harmless. Writes `dr_override` (migration `002_b_household.sql`) and marks the event's message `STOP`. Settlement pays nothing for an overridden event (`cloud/settlement/run_settlement.settle_automated_dr`), and the earnings endpoint drops the payment straight away. There is no penalty. Returns the updated event.

### `GET /api/household/{id}/earnings?run_id&at`
```json
{"total_paise": 20270, "this_month_paise": 1850,
 "by_type": {"dr_incentive": 10333, "absorption_payment": 3120, "discharge_rebate": 2150},
 "by_programme": {"sms_offer": 333, "pump_shift": 10000, "ac_event": 0},
 "entries": [{"date": "2026-04-27", "type": "dr_incentive", "programme": "sms_offer", "amount_paise": 333, "kwh": 0.75, "event_id": "…"}]}
```
`by_type` uses the ledger's `entry_type` values as they are. `programme` splits `dr_incentive` by where it came from (SMS offer, automated pump shift, automated AC event), derived from `linked_event_id`.
Each entry has an `id` (for the detail below) and `slots`. Solar-absorption payments, which settlement writes per 15-minute slot, are shown as one entry per day: `id` is the day's first slot, `amount_paise` and `kwh` are the day's sums, `slots` how many slots were paid. `pool` is the latest settled day's pooled payments (solar absorbed, battery rebate), which are paid from the period budget after contractual DR payments and scaled to fit: `{"date", "scaling_factor", "period_budget_paise", "matched_kwh", "paid_paise"}`, or null. With a scaling factor of 0 those entries are ₹0 and so not in `entries`; `pool` is how the app explains that.
Backup premises additionally get `"backup_fees_paise"` (what they *pay*), shown separately and not part of `total_paise`. Entries with a zero amount are left out of `entries`; `this_month_paise` is the month of `at`.

### `GET /api/household/{id}/earnings/{entry_id}?run_id&at`
One ledger entry, "why this amount": `{"id", "date", "type", "basis", "amount_paise", "matched_kwh", "deficit_kwh", "rank", "ranked_of", "scaling_factor", "period_budget_paise", "event_id", "offer", "running_balance_paise", "slots", "battery_discharge_kwh"}`. `basis` is `verified_reduction` (SMS offer), `ac_event`, `pump_fee`, `solar_absorbed`, `battery_rebate` or `backup_fee`. `offer` (SMS offers only) is `{"event_id", "level_rs", "window_start", "window_end", "verified_kwh"}`. `battery_discharge_kwh` (battery rebates only, else null) is what the community battery discharged that day: the pool the rebate shares out. For a solar-absorption entry it covers the whole day (any of the day's slot ids gives the same answer, with `id` = the first) and `slots` counts the paid slots. `rank` / `ranked_of` are the household's place among that day's entries of the type (battery rebates). 404 if the entry isn't this household's or isn't settled yet at `at`.

### `GET /api/household/{id}/usage?run_id&at`
The latest day whose meter data has arrived by `at` (15-minute import/export), plus a comparison.
```json
{"date": "2026-04-27", "intervals": [{"ts_end": "…", "import_kwh": 0.21, "export_kwh": 0.0}],
 "total_import_kwh": 8.44, "total_export_kwh": 0.0, "similar_homes_median_kwh": 7.47, "evening_share": 0.301}
```
Similar homes have the same rooftop-PV and business status. `evening_share` is the share imported 18:00–22:00 IST. Before any data has arrived: `"date": null`, empty `intervals` and a `reason`. Only the `normal` run records meter data today.

### `GET /api/household/{id}/consent` and `POST /api/household/{id}/consent/{purpose}?granted=true|false`
Same semantics as today's `/api/consent/…`. Purposes: `meter_data_access`, `dr_offers`, `critical_premise_disclosure`, `sensor_hosting`. GET lists all four, with `granted` and `changed_at`. Unknown purpose → 422; unknown household → 404. Not run-scoped: consent is current, not replayed.

### `POST /api/household/{id}/enrol`
Body `{"programme": "pump_smart_plug" | "ac_ir_blaster" | "sms_offers", "channel": "app"}`. Creates an enrolment request (`enrolment` table, status `requested → installed | cancelled`). Repeating a pending request returns it. Returns the request.

### `GET /api/household/{id}/enrolments`
The household's requests, newest first.

### `POST /api/sms/inbound`
An SMS reply, forwarded by the SMS provider (C-4). Body `{"message_id": 812, "from": "HH-013", "body": "YES", "received_at": "…"}`, where `message_id` is ours (sent to the provider as `meta.message_id`) and `received_at` is optional (without it the reply and override defaults above apply). 404 if no SMS with that id was sent to `from`; 422 without `message_id` / `body`. Otherwise 200 `{"action": "accept" | "decline" | "override" | null, "applied": bool, "detail": …}`: the same rules as the reply and override endpoints. A reply that can't be applied (too late, already replied) is stored on the message and reported with `applied: false`, so the provider doesn't retry it.

### `GET /api/household/{id}/community?run_id&at`
The neighbourhood as this household sees it at `at`:
```json
{"run_id": "load_shedding", "at": "…", "batteries": [/* as home.battery, one per block */],
 "paid_out_paise": 119493, "households_paid": 33,
 "backup": {"premises_registered": 6, "premises_served": 6, "premise_minutes": 300, "kwh": 7.0,
            "shown": [{"category": "health", "priority_class": 1}]},
 "recent_events": [{"kind": "backup_start", "ts": "…"}]}
```
`paid_out_paise` counts settled entries only. `backup.shown` lists only premises that granted `critical_premise_disclosure`, by category, never names or ids. `premise_minutes` adds up each premise's time on backup so far. `recent_events`: the last 8 community events in this home's scope, newest first.

### `GET /api/household/{id}/profile`
`{"household_id", "phase", "bus_id", "lang", "sanctioned_load_kw", "has_pv", "pv_kwp", "is_business", "enrolled_at", "backup"}`, where `backup` is `{"category", "priority_class", "max_current_a"}` for a critical premise, else null. Not run-scoped.

### `GET /api/demo/households`
For the app's demo picker: `[{"household_id", "role", "description", "phase"}]` with roles `dr_participant`, `pv_home`, `pump_home`, `ac_home`, `backup_premise`, chosen from `run_id` (default `normal`), a different home per role where possible.

## Deprecations
`/api/citizen/{id}`, `/api/community/{run}`, `/api/dr_eligibility/{id}`, `/api/consent/…` stay until the web citizen page moves to the endpoints above, then they are removed. `/api/citizen/{id}` now takes `run_id` (default `normal`), so its offers, earnings and usage no longer repeat once per run. `/api/community/{run}` now reads the asked-for run's outage and backup (it used to read the `outage` run whatever was asked); the household app uses `/api/household/{id}/community` instead.
