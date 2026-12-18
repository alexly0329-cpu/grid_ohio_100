"""Offline check of normal_weather_load.py with synthetic data of known shape.

Run: python3 research/verify_normal_weather.py
Writes small files in the real EIA-930, NOAA GHCNh and NOAA normals formats,
runs the parsers and the model, and checks that the model recovers the
load the synthetic "truth" would have had under normal weather.
"""

import csv
import math
import random
import statistics
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import normal_weather_load as m


def truth_mw(local, temp, temp24, year):
    kind = m.day_type(local.date())
    daily = 14000 + 2500 * math.sin(math.pi * max(0, local.hour - 5) / 19)
    daily *= {"weekday": 1.0, "saturday": 0.92, "sunday_holiday": 0.88}[kind]
    growth = {2021: 0.90, 2022: 0.92, 2023: 0.94, 2024: 0.97, 2025: 1.0}[year]
    weather = 90 * max(0, 50 - temp) + 160 * max(0, temp - 65) + 120 * max(0, temp - 80) + 60 * max(0, temp24 - 65)
    return growth * daily + weather


def normal_f(month, day, hour):
    seasonal = 52 - 23 * math.cos(2 * math.pi * (month - 1 + (day - 1) / 31 - 0.5) / 12)
    return seasonal + 8 * math.sin(math.pi * (hour - 8) / 12)


def main():
    rng = random.Random(7)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        start = datetime(2020, 12, 29, tzinfo=timezone.utc)
        end = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
        temps, t, wobble = {}, start, 0.0
        while t <= end:
            lst = t.astimezone(m.LST)
            wobble = 0.97 * wobble + rng.gauss(0, 1.6)  # Persistent weather anomalies.
            temps[t] = normal_f(lst.month, min(lst.day, 28), lst.hour) + wobble
            t += timedelta(hours=1)

        # GHCNh file: pipe-delimited, reports at :51 past the hour, degrees C; a few gaps.
        ghcnh = tmp / "ghcnh.psv"
        with ghcnh.open("w", newline="") as s:
            w = csv.writer(s, delimiter="|")
            w.writerow(["STATION", "DATE", "temperature", "temperature_Quality_Code", "temperature_Report_Type"])
            for hour, f in temps.items():
                if rng.random() < 0.01:
                    continue
                stamp = (hour - timedelta(minutes=9)).strftime("%Y-%m-%dT%H:%M:%S")
                w.writerow([m.STATION_GHCN, stamp, f"{(f - 32) * 5 / 9:.1f}", rng.choice(["1", "5", ""]), "FM15"])
            # Rows the parser must drop: erroneous quality code, missing value, other report type.
            for value, quality, report in (("99.0", "7", "FM15"), ("", "", "FM15"), ("99.0", "5", "SOD")):
                w.writerow([m.STATION_GHCN, "2019-06-01T00:00:00", value, quality, report])
        # EIA file: PJM/AEP plus a decoy subregion, UTC hour ending, thousands commas.
        eia = tmp / "eia.csv"
        truth = {}
        with eia.open("w", newline="") as s:
            w = csv.writer(s)
            w.writerow(["Balancing Authority", "Data Date", "Hour Number", "Sub-Region",
                        "Local Time at End of Hour", "UTC Time at End of Hour", "Demand (MW)"])
            t = datetime(2021, 1, 2, tzinfo=timezone.utc)
            while t < datetime(2026, 1, 1, 6, tzinfo=timezone.utc):
                local = (t - timedelta(hours=1)).astimezone(m.EPT)
                if local.year in m.YEARS:
                    mw = truth_mw(local, temps[t], m.trailing_mean(temps, t), local.year) * rng.gauss(1, 0.01)
                    stamp = t.strftime("%m/%d/%Y %I:%M:%S %p").lstrip("0")
                    w.writerow(["PJM", "", "", "AEP", "", stamp, f"{round(mw):,}"])
                    w.writerow(["PJM", "", "", "DOM", "", stamp, "1"])
                t += timedelta(hours=1)
        normals_path = tmp / "normals.csv"
        with normals_path.open("w", newline="") as s:
            w = csv.writer(s)
            w.writerow(["STATION", "DATE", "HLY-TEMP-NORMAL"])
            for month in range(1, 13):
                for day in range(1, 32):
                    try:
                        datetime(2001, month, day)
                    except ValueError:
                        continue
                    for hour in range(1, 25):  # NOAA style: 01 to 24 LST.
                        when = datetime(2001, month, day) + timedelta(hours=hour)
                        w.writerow([m.STATION_GHCN, f"{month:02d}-{day:02d}T{hour:02d}:00:00",
                                    f"{normal_f(when.month, min(when.day, 28), when.hour):.1f}"])

        load = m.read_load([eia])
        assert all(v > 1000 for v in load.values()), "decoy subregion leaked in"
        raw = m.read_ghcnh([ghcnh])
        assert min(raw).year == 2020, "a bad weather row was kept"
        filled_temps, filled = m.fill_gaps(raw, start, end)
        normals = m.read_normals(normals_path)
        assert len(normals) == 8760, len(normals)
        hours, stats = m.build(load, filled_temps, normals)
        assert len(hours) == 8760, len(hours)

        nt = {h["utc"]: h["normal_f"] for h in hours}
        errors = []
        for h in hours:
            prior = [nt.get(h["utc"] - timedelta(hours=k)) for k in range(24)]
            if None in prior:
                continue
            expect = truth_mw(h["local"], h["normal_f"], statistics.fmean(prior), 2025)
            errors.append(abs(h["normal_mw"] - expect) / expect)
        mape = statistics.fmean(errors)
        summary = m.summarize(hours, stats, {})
        print(f"Filled {filled} gaps; R2 {stats['r2']:.4f}; hold-out MAPE {stats['holdout_mape']:.2%}; "
              f"normal-year error vs truth {mape:.2%}; weather effect {summary['annual']['weather_effect_pct']:+.2f}%")
        assert stats["r2"] > 0.95
        assert mape < 0.02, mape
        assert len(summary["shape"]["normal_weekday"]) == 12 and len(summary["shape"]["normal_weekday"][0]) == 24
        m.write_outputs(hours, summary, tmp / "out")
        assert (tmp / "out" / "normal_load.json").is_file()
    print("All normal-weather checks pass.")


if __name__ == "__main__":
    main()
