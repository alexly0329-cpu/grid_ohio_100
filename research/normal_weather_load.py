"""Normal-weather load shape for the PJM AEP zone.

Run: python3 research/normal_weather_load.py
Requires Python 3.9 or newer and no extra packages. The first run downloads
public data (about 1 GB streamed, about 70 MB kept) into research/data/raw/.
Later runs reuse that cache. Use --offline to forbid downloads.

What it answers
    "How much power would the AEP zone have used in 2025, hour by hour,
    if the weather had been exactly normal?"

Why a supply desk cares
    Weather forecasts lose most of their skill after about 12 to 15 days.
    Past that window, a desk sizes hedges and prices load against normal
    weather: the 30-year average temperature for each hour of the year.

Method, in three steps
    1. Learn how load reacts to temperature. For each clock hour (HE 1 to
       HE 24, Eastern Prevailing Time) fit one least-squares regression of
       zone load on temperature, day type, month and year (2021 to 2025).
    2. Replay a normal year. Feed NOAA's 1991-2020 hourly temperature
       normals for Columbus through the same equations, on the 2025
       calendar and at the 2025 load level.
    3. Average into a shape. Group the 8,760 normal-weather hours by month,
       day type and hour. Compare with what 2025 actually used.

Public sources
    Load: EIA-930 hourly demand by balancing-authority subregion, PJM / AEP.
          https://www.eia.gov/electricity/gridmonitor/
    Weather: NOAA NCEI Global Historical Climatology Network hourly (GHCNh),
          Columbus John Glenn Intl, station USW00014821.
    Normals: NOAA NCEI U.S. Hourly Climate Normals 1991-2020, USW00014821.

Limits (also shown on the website)
    One weather station (Columbus) stands in for the whole AEP zone, which
    also covers parts of WV, VA, KY, IN, MI and TN. Hourly normals are
    smooth averages, so normal-weather peaks sit below a 50/50 peak
    forecast; this file shapes energy, it does not forecast peaks.
    Year effects absorb load growth, including new data centers.

Vocabulary
    MW   = megawatt, rate of electricity use.
    GWh  = gigawatt-hour = 1,000 MWh, electricity used over a period.
    HE   = hour ending; HE 17 is 16:00 to 17:00 local clock time.
    EPT  = Eastern Prevailing Time, the clock PJM uses (EST or EDT).
    HDD/CDD-style terms = how far the temperature sits below a heating
           threshold or above a cooling threshold.
"""

import argparse
import csv
import io
import json
import math
import random
import statistics
import sys
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
RAW = HERE / "data" / "raw"
SITE_DATA = HERE.parent / "data"
EPT = ZoneInfo("America/New_York")
LST = timezone(timedelta(hours=-5))  # NOAA normals use local standard time.

YEARS = [2021, 2022, 2023, 2024, 2025]
TARGET_YEAR = 2025
BA, ZONE = "PJM", "AEP"
STATION_GHCN = "USW00014821"
STATION_NAME = "Columbus John Glenn Intl (KCMH)"

EIA_URL = "https://www.eia.gov/electricity/gridmonitor/sixMonthFiles/EIA930_SUBREGION_{year}_{half}.csv"
GHCNH_URL = ("https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/"
             "access/by-year/{year}/psv/GHCNh_{station}_{year}.psv")
NORMALS_URL = "https://www.ncei.noaa.gov/data/normals-hourly/1991-2020/access/{station}.csv"

# Temperature thresholds in degrees F. Basis: common utility practice
# (65 F balance point), with a lower heating knee and a steeper cooling knee.
HEAT_KNOT, COOL_KNOT, HOT_KNOT = 50.0, 65.0, 80.0
DAILY_HEAT_BASE, DAILY_COOL_BASE = 60.0, 65.0
MAX_GAP_HOURS = 6  # Fill weather gaps up to this length by straight lines.
HOLDOUT_SHARE = 0.2  # Share of days kept back to test the model.


# ---------------------------------------------------------------- download
def fetch(url, path, offline, keep=None):
    """Download url to path once. keep(line) filters a large CSV while streaming."""
    if path.is_file():
        return path
    if offline:
        raise SystemExit(f"Missing {path}. Run without --offline to download it.")
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {url}", flush=True)
    request = urllib.request.Request(url, headers={"User-Agent": "grid-ohio-research"})
    tmp = path.with_suffix(".part")
    with urllib.request.urlopen(request, timeout=120) as response, tmp.open("w", encoding="utf-8", newline="") as out:
        text = io.TextIOWrapper(response, encoding="utf-8-sig", errors="replace", newline="")
        header = text.readline()
        out.write(header)
        for line in text:
            if keep is None or keep(line):
                out.write(line)
    tmp.replace(path)
    return path


def download_all(offline):
    files = {"load": [], "weather": [], "normals": None}
    zone_tag = f",{ZONE},"
    for year in YEARS:
        for half in ("Jan_Jun", "Jul_Dec"):
            url = EIA_URL.format(year=year, half=half)
            # Keep only PJM rows that mention the AEP subregion; parsed strictly later.
            keep = lambda line: line.startswith(BA) and zone_tag in line.replace('"', "")
            files["load"].append(fetch(url, RAW / f"eia930_{ZONE.lower()}_{year}_{half}.csv", offline, keep))
        url = GHCNH_URL.format(year=year, station=STATION_GHCN)
        files["weather"].append(fetch(url, RAW / f"ghcnh_{STATION_GHCN}_{year}.psv", offline))
    files["normals"] = fetch(NORMALS_URL.format(station=STATION_GHCN), RAW / f"normals_hourly_{STATION_GHCN}.csv", offline)
    return files


# ----------------------------------------------------------------- parsing
def number(text):
    text = str(text).strip().replace(",", "").rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ").strip()
    return float(text) if text else None


def column(header, *names):
    lowered = [h.strip().lower() for h in header]
    for name in names:
        if name.lower() in lowered:
            return lowered.index(name.lower())
    raise ValueError(f"None of {names} in columns {header}")


def parse_eia_time(text):
    text = text.strip()
    for fmt in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    raise ValueError(f"Unknown EIA time {text!r}")


def read_load(paths):
    """Return {utc hour ending: MW} for PJM / AEP."""
    load = {}
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.reader(stream)
            header = next(rows)
            ba = column(header, "Balancing Authority")
            sub = column(header, "Sub-Region", "Subregion")
            utc = column(header, "UTC Time at End of Hour")
            mw = column(header, "Demand (MW)")
            for row in rows:
                if len(row) <= max(ba, sub, utc, mw) or row[ba].strip() != BA or row[sub].strip() != ZONE:
                    continue
                value = number(row[mw])
                if value is not None and value > 0:
                    load[parse_eia_time(row[utc])] = value
    return load


def read_ghcnh(paths):
    """Return {utc hour: degrees F}, averaging reports that round to the same hour."""
    readings = defaultdict(list)
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream, delimiter="|", quoting=csv.QUOTE_NONE):
                if row["temperature_Report_Type"].strip() not in ("FM15", "FM16", "FM12", ""):
                    continue
                value = row["temperature"].strip()  # degrees C
                # Blank or 0, 1, 4, 5, 9 = passed quality control; others are suspect or wrong.
                if not value or row["temperature_Quality_Code"].strip() not in ("", "0", "1", "4", "5", "9"):
                    continue
                stamp = datetime.fromisoformat(row["DATE"]).replace(tzinfo=timezone.utc)
                hour = (stamp + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
                readings[hour].append(float(value) * 9 / 5 + 32)
    return {hour: statistics.fmean(values) for hour, values in readings.items()}


def fill_gaps(series, start, end):
    """Hourly series from start to end; straight-line fill for short gaps."""
    hours, t = [], start
    while t <= end:
        hours.append(t)
        t += timedelta(hours=1)
    out, filled = {}, 0
    known = [h for h in hours if h in series]
    for a, b in zip(known, known[1:]):
        out[a] = series[a]
        gap = int((b - a).total_seconds() // 3600)
        if 1 < gap <= MAX_GAP_HOURS + 1:
            for k in range(1, gap):
                out[a + timedelta(hours=k)] = series[a] + (series[b] - series[a]) * k / gap
                filled += 1
    if known:
        out[known[-1]] = series[known[-1]]
    return out, filled


def read_normals(path):
    """Return {(month, day, LST hour 0-23): degrees F} from NOAA hourly normals."""
    normals = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        key = next(k for k in rows.fieldnames if k.strip().upper() == "HLY-TEMP-NORMAL")
        for row in rows:
            value = number(row[key])
            if value is None or value < -100:
                continue
            stamp = row["DATE"].strip()  # e.g. 01-01T01:00:00, local standard time
            month, day = int(stamp[0:2]), int(stamp[3:5])
            hour = int(stamp[6:8])
            when = datetime(2001, month, day) + timedelta(hours=hour)  # 24 rolls to next day
            normals[(when.month, when.day, when.hour)] = value
    return normals


# ---------------------------------------------------------------- calendar
def nth_weekday(year, month, weekday, n):
    first = date(year, month, 1)
    shift = (weekday - first.weekday()) % 7
    if n > 0:
        return first + timedelta(days=shift + 7 * (n - 1))
    last = (date(year, month + 1, 1) if month < 12 else date(year + 1, 1, 1)) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def nerc_holidays(year):
    """NERC off-peak holidays; Sunday holidays move to Monday."""
    days = {date(year, 1, 1), nth_weekday(year, 5, 0, -1), date(year, 7, 4),
            nth_weekday(year, 9, 0, 1), nth_weekday(year, 11, 3, 4), date(year, 12, 25)}
    return {d + timedelta(days=1) if d.weekday() == 6 else d for d in days}


HOLIDAYS = set().union(*(nerc_holidays(y) for y in range(2020, 2027)))


def day_type(local_day):
    if local_day.weekday() == 6 or local_day in HOLIDAYS:
        return "sunday_holiday"
    return "saturday" if local_day.weekday() == 5 else "weekday"


# ------------------------------------------------------------------- model
def features(local, temp, temp24, year):
    """Regression inputs for one hour. The clock hour picks the equation."""
    kind = day_type(local.date())
    x = [1.0,
         max(0.0, HEAT_KNOT - temp), max(0.0, temp - COOL_KNOT), max(0.0, temp - HOT_KNOT),
         max(0.0, DAILY_HEAT_BASE - temp24), max(0.0, temp24 - DAILY_COOL_BASE),
         float(kind == "saturday"), float(kind == "sunday_holiday")]
    x += [float(local.month == m) for m in range(2, 13)]
    x += [float(year == y) for y in YEARS[:-1]]  # TARGET_YEAR is the base level.
    return x


def solve(xs, ys, ridge=1e-6):
    """Ordinary least squares by normal equations (tiny ridge keeps it stable)."""
    k = len(xs[0])
    a = [[0.0] * k for _ in range(k)]
    b = [0.0] * k
    for x, y in zip(xs, ys):
        for i in range(k):
            xi = x[i]
            if xi:
                b[i] += xi * y
                row = a[i]
                for j in range(k):
                    row[j] += xi * x[j]
    for i in range(k):
        a[i][i] += ridge
    for col in range(k):  # Gauss-Jordan with partial pivoting.
        pivot = max(range(col, k), key=lambda r: abs(a[r][col]))
        a[col], a[pivot], b[col], b[pivot] = a[pivot], a[col], b[pivot], b[col]
        p = a[col][col]
        for j in range(col, k):
            a[col][j] /= p
        b[col] /= p
        for r in range(k):
            if r != col and a[r][col]:
                f = a[r][col]
                for j in range(col, k):
                    a[r][j] -= f * a[col][j]
                b[r] -= f * b[col]
    return b


def predict(beta, x):
    return sum(b * v for b, v in zip(beta, x))


def trailing_mean(series, hour, n=24):
    values = [series.get(hour - timedelta(hours=k)) for k in range(n)]
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if len(values) >= n // 2 else None


def build(load, temps, normals, seed=2025):
    """Fit the 24 hourly equations and replay the target year under normal weather."""
    samples = []  # (utc, local, x, y)
    for utc, mw in sorted(load.items()):
        start = utc - timedelta(hours=1)  # Load is hour ending; use the hour's start for the clock.
        local = start.astimezone(EPT)
        if local.year not in YEARS:
            continue
        temp = temps.get(utc)
        temp24 = trailing_mean(temps, utc)
        if temp is None or temp24 is None:
            continue
        samples.append((utc, local, features(local, temp, temp24, local.year), mw))
    if len(samples) < 24 * 300:
        raise SystemExit(f"Only {len(samples)} matched load/weather hours; check the downloads.")

    rng = random.Random(seed)
    test_days = {d for d in sorted({s[1].date() for s in samples}) if rng.random() < HOLDOUT_SHARE}
    betas, test_errors, fit_errors = {}, [], []
    for he in range(1, 25):
        rows = [s for s in samples if s[1].hour + 1 == he]
        train = [s for s in rows if s[1].date() not in test_days]
        beta = solve([s[2] for s in train], [s[3] for s in train])
        test_errors += [abs(predict(beta, s[2]) - s[3]) / s[3] for s in rows if s[1].date() in test_days]
        beta = solve([s[2] for s in rows], [s[3] for s in rows])  # Refit on all days.
        fit_errors += [(predict(beta, s[2]), s[3]) for s in rows]
        betas[he] = beta
    mean_y = statistics.fmean(y for _, y in fit_errors)
    r2 = 1 - sum((y - p) ** 2 for p, y in fit_errors) / sum((y - mean_y) ** 2 for _, y in fit_errors)

    # Normal temperatures on the target-year clock (normals are keyed by LST).
    first = datetime(TARGET_YEAR, 1, 1, tzinfo=EPT).astimezone(timezone.utc)
    last = datetime(TARGET_YEAR + 1, 1, 1, tzinfo=EPT).astimezone(timezone.utc)
    normal_temp, t = {}, first - timedelta(hours=24)
    while t <= last:
        lst = t.astimezone(LST)
        key = (lst.month, lst.day, lst.hour) if (lst.month, lst.day) != (2, 29) else (2, 28, lst.hour)
        normal_temp[t] = normals[key]
        t += timedelta(hours=1)

    hours = []
    t = first + timedelta(hours=1)
    while t <= last:  # Each hour ending in the target year.
        local = (t - timedelta(hours=1)).astimezone(EPT)
        he = local.hour + 1
        x = features(local, normal_temp[t], trailing_mean(normal_temp, t), TARGET_YEAR)
        hours.append({"utc": t, "local": local, "he": he, "kind": day_type(local.date()),
                      "normal_mw": predict(betas[he], x), "actual_mw": load.get(t),
                      "normal_f": normal_temp[t], "actual_f": temps.get(t)})
        t += timedelta(hours=1)
    return hours, {"r2": r2, "holdout_mape": statistics.fmean(test_errors), "fit_hours": len(samples),
                   "holdout_days": len(test_days), "betas": betas}


# ----------------------------------------------------------------- outputs
def mean(values):
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def summarize(hours, stats, notes):
    months = []
    for m in range(1, 13):
        rows = [h for h in hours if h["local"].month == m]
        both = [h for h in rows if h["actual_mw"] is not None]
        months.append({
            "month": m,
            "normal_avg_mw": round(mean(h["normal_mw"] for h in rows)),
            "actual_avg_mw": round(mean(h["actual_mw"] for h in rows)),
            "normal_gwh": round(sum(h["normal_mw"] for h in rows) / 1000, 1),
            "actual_gwh": round(sum(h["actual_mw"] for h in both) / 1000, 1),
            "weather_effect_gwh": round(sum(h["actual_mw"] - h["normal_mw"] for h in both) / 1000, 1),
            "normal_peak_mw": round(max(h["normal_mw"] for h in rows)),
            "actual_peak_mw": round(max(h["actual_mw"] for h in both)),
            "normal_temp_f": round(mean(h["normal_f"] for h in rows), 1),
            "actual_temp_f": round(mean(h["actual_f"] for h in rows), 1),
        })

    def grid(kind, field):
        out = []
        for m in range(1, 13):
            out.append([round(mean(h[field] for h in hours if h["local"].month == m and h["he"] == he
                                   and (h["kind"] == "weekday") == (kind == "weekday")) or 0)
                        for he in range(1, 25)])
        return out

    both = [h for h in hours if h["actual_mw"] is not None]
    normal_peak = max(hours, key=lambda h: h["normal_mw"])
    actual_peak = max(both, key=lambda h: h["actual_mw"])
    normal_gwh = sum(h["normal_mw"] for h in both) / 1000
    actual_gwh = sum(h["actual_mw"] for h in both) / 1000
    return {
        "meta": {
            "zone": f"{BA} {ZONE} transmission zone", "target_year": TARGET_YEAR,
            "fit_years": f"{YEARS[0]}-{YEARS[-1]}", "station": STATION_NAME,
            "normals": "NOAA NCEI U.S. Hourly Climate Normals 1991-2020",
            "time": "Hour ending (HE 1-24), Eastern Prevailing Time",
            "sources": [EIA_URL.format(year=TARGET_YEAR, half="Jan_Jun"),
                        GHCNH_URL.format(year=TARGET_YEAR, station=STATION_GHCN),
                        NORMALS_URL.format(station=STATION_GHCN)],
            "created": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            **notes,
        },
        "fit": {"r2": round(stats["r2"], 4), "holdout_mape_pct": round(stats["holdout_mape"] * 100, 2),
                "fit_hours": stats["fit_hours"], "holdout_days": stats["holdout_days"]},
        "annual": {
            "hours_compared": len(both),
            "normal_gwh": round(normal_gwh, 1), "actual_gwh": round(actual_gwh, 1),
            "weather_effect_pct": round((actual_gwh / normal_gwh - 1) * 100, 2),
            "normal_peak_mw": round(normal_peak["normal_mw"]),
            "normal_peak_when": normal_peak["local"].strftime("%b %d, HE ") + str(normal_peak["he"]),
            "actual_peak_mw": round(actual_peak["actual_mw"]),
            "actual_peak_when": actual_peak["local"].strftime("%b %d, HE ") + str(actual_peak["he"]),
        },
        "monthly": months,
        "shape": {"normal_weekday": grid("weekday", "normal_mw"), "normal_weekend": grid("weekend", "normal_mw"),
                  "actual_weekday": grid("weekday", "actual_mw"), "actual_weekend": grid("weekend", "actual_mw")},
    }


def write_outputs(hours, summary, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "normal_load.json").write_text(json.dumps(summary, separators=(",", ":")), encoding="utf-8")
    with (out_dir / "normal_load_8760.csv").open("w", encoding="utf-8", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(["utc_hour_ending", "ept_date", "he_ept", "day_type", "normal_temp_f", "actual_temp_f",
                    "normal_weather_mw", "actual_mw"])
        for h in hours:
            w.writerow([h["utc"].strftime("%Y-%m-%d %H:%M"), h["local"].strftime("%Y-%m-%d"), h["he"], h["kind"],
                        round(h["normal_f"], 1), "" if h["actual_f"] is None else round(h["actual_f"], 1),
                        round(h["normal_mw"]), "" if h["actual_mw"] is None else round(h["actual_mw"])])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="use cached downloads only")
    parser.add_argument("--out", type=Path, default=SITE_DATA, help="folder for website outputs")
    args = parser.parse_args(argv)
    files = download_all(args.offline)
    load = read_load(files["load"])
    raw_temps = read_ghcnh(files["weather"])
    start = datetime(YEARS[0], 1, 1, tzinfo=timezone.utc) - timedelta(days=2)
    end = datetime(YEARS[-1] + 1, 1, 1, 12, tzinfo=timezone.utc)
    temps, filled = fill_gaps(raw_temps, start, end)
    normals = read_normals(files["normals"])
    print(f"Load hours {len(load):,}; weather hours {len(raw_temps):,} (+{filled:,} filled); normals {len(normals):,}")
    hours, stats = build(load, temps, normals)
    summary = summarize(hours, stats, {"weather_hours_filled": filled})
    write_outputs(hours, summary, args.out)
    a, f = summary["annual"], summary["fit"]
    print(f"Fit R2 {f['r2']:.3f}; hold-out error (MAPE) {f['holdout_mape_pct']:.2f}% on {f['holdout_days']} days")
    print(f"{TARGET_YEAR}: actual {a['actual_gwh']:,.0f} GWh vs normal-weather {a['normal_gwh']:,.0f} GWh "
          f"({a['weather_effect_pct']:+.2f}%)")
    print(f"Wrote {args.out / 'normal_load.json'} and normal_load_8760.csv")


if __name__ == "__main__":
    sys.exit(main())
