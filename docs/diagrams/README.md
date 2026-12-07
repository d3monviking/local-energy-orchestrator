# Diagrams for the write-up

Each figure has an editable source next to its rendered `.svg` and `.png`.
Box-and-arrow diagrams are Mermaid (`.mmd`); the data figures are generated
from the simulation and economics outputs, so their numbers are real.

| # | Figure | Source | Shows |
|---|---|---|---|
| 1 | `01_system_context` | `.mmd` | Actors and the operator boundary (LEO commands only its own assets) |
| 2 | `02_layered_architecture` | `.mmd` | Field / edge gateway / cloud, C1–C15, protocol on each link |
| 3 | `03_data_flow_latency` | `.mmd` | Timing on every arrow: why LEO plans day-ahead and follows the plan live |
| 4 | `04_energy_day` | `charts.py` (Postgres runs) | Peak day (27 Apr), demo DT: loading of each phase with/without LEO, battery charge/discharge, smart-plug shift |
| 5 | `05_money_flow` | `charts.py` (README figures) | Operator and BESCOM, year 1, peri-urban 100 kVA with islanding |
| 6 | `06a/b/c_sequence_*` | `.mmd` | Day-ahead plan, load shedding with islanding, unplanned fault |
| 7 | `07_mode_state_machine` | `.mmd` | Modes, triggers and owning component |
| 8 | `08_decision_pipeline` | `.mmd` | Forecast → network → plan → DR → approval → follow the plan → settle |
| 9 | `09_deal_zone` | `charts.py` (README figures) | Fee per evening kWh: operator's 12% (₹6.87) vs BESCOM's maximum (₹7.88) |
| 10 | `10_data_model` | `gen_er.py` (contracts/ddl.sql) | Database schema |
| 11 | `11_returns_by_dt` | `charts.py` (README figures) | Operator IRR by DT, with/without islanding, against 12–14% |

Regenerate:

```
python docs/diagrams/gen_er.py
POSTGRES_PORT=5433 python docs/diagrams/charts.py   # needs matplotlib, pandas, psycopg2 and the recorded runs; money figures are typed in from the README
node --experimental-websocket docs/diagrams/render.mjs                          # (Node 20; Node 22+ needs no flag) all .mmd -> .svg + .png (headless Chrome, Mermaid from CDN)
```
