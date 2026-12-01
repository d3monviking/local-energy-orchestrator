# Fault tolerance: what LEO does when things break, and how that was checked

## The principle

Two kinds of traffic, treated differently.

* **Control** (safety): sensors and batteries to the gateway, and the gateway's decisions. It must never wait for the cloud, the
  internet, a database or a radio. The gateway records to its own disk first, keeps its approved plan and registry on that disk, and
  the inverters carry their own protections (a watchdog that idles them if the gateway goes quiet, anti-islanding on grid loss).
* **Records** (money and accountability): what the gateway sends the cloud, what the cloud sends the DISCOM and households. These
  must not be lost or doubled, but may be late. They are queued durably and delivered at least once to a receiver that ignores
  repeats, which in effect is exactly once.

## What happens when

| fault | what LEO does | checked by |
|---|---|---|
| internet or cloud database down (cut, stopped, frozen mid-query, connections killed repeatedly) | control continues; every record queues on the gateway's disk and arrives later, in order, once | scenarios S1, S2, S10, S11 |
| gateway process killed (even with the cloud also down) | restarts, resumes the day from its checkpoint, keeps and later delivers its unsent rows | S3 |
| gateway's own disk file corrupt, full or failing | corrupt file set aside and what is readable salvaged; failing writes fall back to bounded memory (telemetry shed first) | S7, unit tests |
| inverters or backup meters unreachable | ticks still acknowledged within about a second; outage logic still runs on the sensors; no reading is invented for the blind interval | S4, S8 |
| MQTT broker restarts, or the gateway is down while sensors publish | reconnects by itself; the broker holds sensor messages for it (not clock ticks) | S5, S14 |
| junk, floods, unknown devices | rejected and counted; still ticking | S6, S13 |
| clock ticks missing | the gap is recorded as a gap, never as one long interval of the last reading | S9 |
| system clock steps backwards past the running day | drops that day and starts the one the clock now says | unit tests, live run |
| late, repeated or out-of-order sensor reports | newest timestamp wins; a sensor clock ahead of the gateway's is rejected | unit tests |
| plan withdrawn or rejected after the day began | batteries held at 0 kW within about 5 s of the link being up; resume if approved again | S12 |
| radio sensors dead while the grid fails | the inverters' wired grid-present reading detects the outage and its end | S15, full-day live run |
| DISCOM posts a planned cut while the gateway is cut off | gateway pulls it when the link returns, raises its reserve, confirms it; a cancellation stands the reserve down | S16 |
| gateway goes silent | alarm in the operator console and on the operator channel; cleared when it reports | S17 |
| DISCOM's system down when a recommendation is raised | the push is a database row written with the recommendation; retried for 72 h in order; status shown on the card | unit tests, live run (delivered on the 7th attempt) |

`tests/chaos/chaos.py` injects the live faults against the running stack (`python -m tests.chaos.chaos`): 17 scenarios, 70 checks,
all passing on the final build. The rest are unit tests against the real classes and a real Postgres.

## What is guaranteed, link by link

| link | guarantee |
|---|---|
| gateway to cloud database | effectively once: at-least-once delivery, repeat-safe inserts. Lost only if the gateway's disk dies before delivery, or if the buffer cap sheds old telemetry; rows the cloud rejects are kept in a dead-letter table |
| sensors to gateway | not guaranteed (radio, unconfirmed uplinks). MQTT is at least once and repeats are ignored; a lost message is tolerated because the next batch restates the supply state and the forecast fills a missing reading |
| cloud to DISCOM (push) | at least once, in order per recommendation, with an idempotency key; the dashboard is the source of truth, so a missed push is never a lost recommendation |
| DISCOM to cloud to gateway (planned cuts) | at least once, acknowledged by the gateway |
| cloud to households (SMS) | none yet: a failed send is stored but not retried (Person B's module) |

## Known limits (decided, not forgotten)

* Cloud database backups: records are safe in transit, not against the loss of the one database.
* Authentication on the gateway's and the cloud's endpoints, and on MQTT.
* An inverter that accepts commands but does not move is not detected; neither is a dead sensor on its own (the inverters cover
  outage detection, but a silent far-end sensor means the voltage rule runs on its last reading).
* The gateway's own mains power depends on a UPS that is a hardware assumption; nothing reads the UPS. A dead gateway is
  noticed (the silence alarm) but not prevented.
* One gateway per transformer, no redundancy.
* The real-clock path (`GATEWAY_CLOCK=system`) is tested with a fake clock, not run against real sensors.
* Household SMS retry (Person B).
