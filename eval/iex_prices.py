"""eval/iex_prices.py: IEX day-ahead market prices, hour by hour, for the economics.

Reads the IEX "DAM Market Snapshot" exports kept in arch/iex_prices/ (one file
per month, 15-minute blocks, MCP in Rs/MWh) and writes eval/data/iex_dam_hourly.csv:
one row per date and IST hour with the mean of the four 15-minute MCPs, in
Rs/kWh. eval/economics.py prices each simulated day's grid import with that
day's prices.

    python -m eval.iex_prices            # arch/iex_prices/*.xlsx -> eval/data/iex_dam_hourly.csv

The .xlsx files are read with the standard library (zipfile + XML), so no
spreadsheet package is needed.
"""

from __future__ import annotations

import csv
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "arch" / "iex_prices"
# Earlier single-window exports kept in arch/ itself (Apr-May 2026, Nov-Dec 2026).
EXTRA = sorted((HERE.parent / "arch").glob("DAM_Market Snapshot*.xlsx"))
OUT = HERE / "data" / "iex_dam_hourly.csv"
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _rows(path: Path) -> list[dict[str, str | None]]:
    """Cell values of the first sheet, one dict (column letter -> text) per row."""
    z = zipfile.ZipFile(path)
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
    sheet = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))[0]
    out = []
    for row in ET.fromstring(z.read(sheet)).iter(f"{{{_NS['m']}}}row"):
        vals: dict[str, str | None] = {}
        for c in row.findall("m:c", _NS):
            col = re.match(r"[A-Z]+", c.get("r")).group()
            v = c.find("m:v", _NS)
            if v is None:
                t = c.find(".//m:t", _NS)
                vals[col] = t.text if t is not None else None
            else:
                vals[col] = shared[int(v.text)] if c.get("t") == "s" else v.text
        out.append(vals)
    return out


def read_blocks(src: Path = SRC, extra: list[Path] = EXTRA) -> dict[str, dict[int, list[float]]]:
    """{ISO date: {IST hour 0-23: [MCP Rs/kWh per 15-min block]}}.

    Columns in the IEX export: A Date (dd-mm-yyyy), B Hour (1-24, hour 1 =
    00:00-01:00), C Time Block, ..., H MCP (Rs/MWh). Consecutive monthly
    exports share their boundary day; a block seen twice is kept once.
    """
    seen: dict[tuple[str, str], tuple[int, float]] = {}   # (date, time block) -> (hour, MCP)
    for f in [*sorted(src.glob("*.xlsx")), *extra]:
        for r in _rows(f):
            try:
                day = datetime.strptime(r["A"], "%d-%m-%Y").date().isoformat()
                hour = int(r["B"]) - 1
                mcp = float(r["H"]) / 1000.0
            except (KeyError, TypeError, ValueError):
                continue  # title and header rows
            if 0 <= hour <= 23:
                seen[(day, r.get("C") or "")] = (hour, mcp)
    days: dict[str, dict[int, list[float]]] = {}
    for (day, _block), (hour, mcp) in seen.items():
        days.setdefault(day, {}).setdefault(hour, []).append(mcp)
    return days


def write_csv(days: dict[str, dict[int, list[float]]], out: Path = OUT) -> int:
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "hour_ist", "rs_per_kwh", "blocks"])
        for day in sorted(days):
            for hour in sorted(days[day]):
                b = days[day][hour]
                w.writerow([day, hour, f"{sum(b) / len(b):.4f}", len(b)])
                n += 1
    return n


def latest_same_date(prices: dict[str, list[float]], days: set[str]) -> dict[str, list[float]]:
    """For each simulated ISO date, the prices of the most recent date in the
    table with the same month and day (so a 2025 weather day can be priced at
    2026 prices). Dates with no match in any year are left out."""
    by_md: dict[str, str] = {}
    for d in sorted(prices):
        by_md[d[5:]] = d                       # later years overwrite earlier ones
    return {d: prices[by_md[d[5:]]] for d in days if d[5:] in by_md}


def load(path: Path = OUT) -> dict[str, list[float]]:
    """{ISO date: 24 hourly prices in Rs/kWh}; only dates with all 24 hours."""
    by_day: dict[str, dict[int, float]] = {}
    with open(path) as fh:
        for row in csv.DictReader(fh):
            by_day.setdefault(row["date"], {})[int(row["hour_ist"])] = float(row["rs_per_kwh"])
    return {d: [h[i] for i in range(24)] for d, h in by_day.items() if len(h) == 24}


if __name__ == "__main__":
    days = read_blocks(Path(sys.argv[1]) if len(sys.argv) > 1 else SRC)
    short = [d for d, h in days.items() if len(h) != 24 or any(len(b) != 4 for b in h.values())]
    n = write_csv(days)
    print(f"{len(days)} days, {n} hourly rows -> {OUT.relative_to(HERE.parent)}"
          f" ({min(days)} to {max(days)}); incomplete days: {short or 'none'}")
