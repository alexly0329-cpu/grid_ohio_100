"""Data-center electricity cost-to-serve and regional price comparison.

Run: python3 energy_cost_to_serve.py
Requires Python 3.9 or newer, no extra packages, and the adjacent data folder.
Generates monthly and Monte Carlo charts, plus a sensitivity tornado chart,
HTML scenario tables, and the full scenario CSV beside this script.

This file contains the teaching model; historical PJM and MISO prices
are stored in the adjacent data folder. It compares AEP-DAYTON HUB and INDIANA.HUB energy cost
for the same assumed customer and the same physical hours. The cost stack
and sample contracts use both markets; customer demand, supplier offers, and
all non-energy charges are simulated for learning. These results are not
customer bills, current offers, forecasts, or regional tariff comparisons.

Vocabulary:
    MW  = megawatt, the rate of electricity use (power).
    MWh = megawatt-hour, electricity used during a period (energy).
    LMP = locational marginal price, a wholesale price for a specific
          location and hour; it reflects energy, congestion, and losses.
    EPT = Eastern Prevailing Time, the local clock shown by PJM.
    EST = Eastern Standard Time, fixed at UTC minus five hours in MISO files.
    UTC = a common world clock used here to match the same physical hour.
    HE  = hour ending; HE 1 is the hour from 00:00 to 01:00 EST.
    CSV = comma-separated values, a text table.
"""

import csv
import json
from collections import Counter
from html import escape
import math
import random
import statistics
from datetime import date, datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from zoneinfo import ZoneInfo

DATA_DIR = Path(__file__).resolve().parent / "data"


# CHANGE THESE ASSUMPTIONS to try other fictional customers or offers.
# Basis: Illustrative 90% load factor: 85*16 +100*8 =2160 MWh/day; not metered data.
LOAD_BY_HOUR_MW = [85.0] * 16 + [100.0] * 8
# Basis: Round illustrative supplier fee; no actual quote; see model_assumption_register().
INDEX_ADDER_USD_PER_MWH = 5.0
# Basis: Keep user-selected 70 MW: 77.8% annual hedge and 15 MW normal minimum-load cushion; not optimality.
BLOCK_MW = 70.0

# Basis: Illustrative coincident obligation, separate from 100 MW peak; not a verified capacity tag.
CAPACITY_ALLOCATED_MW = 75.0
# Basis: Round stress-test anchor, not a PJM/MISO auction result.
CAPACITY_USD_PER_MW_DAY = 200.0
# Basis: Assumed peak-based billing proxy, not a verified rider determinant.
TRANSMISSION_BILLING_MW = 100.0
# Basis: Illustrative daily charge; replace with actual site tariff, avoiding overlap.
TRANSMISSION_USD_PER_MW_DAY = 35.0
# Basis: Illustrative usage-linked allowance, not a sourced market average.
ANCILLARY_USD_PER_MWH = 2.0
# Basis: Teaching cost-stack allowance only; do not add to offers again.
RISK_PREMIUM_USD_PER_MWH = 1.0
# Basis: Teaching cost-plus markup only, not a sourced industry margin.
SUPPLIER_MARGIN_PERCENT = 3.0

START_DATE = date(2025, 1, 1)
END_DATE = date(2025, 12, 31)
NODE_ID = "34497127"
NODE_NAME = "AEP-DAYTON HUB"
MISO_NODE_NAME = "INDIANA.HUB"
EASTERN = ZoneInfo("America/New_York")
MISO_EST = timezone(timedelta(hours=-5))
PJM_SOURCE_URL = "https://dataminer2.pjm.com/feed/da_hrl_lmps"
PJM_RETRIEVED_DATE = "2026-10-26"
MISO_SOURCE_URL = "https://www.misoenergy.org/markets-and-operations/real-time--market-data/market-reports/"
MISO_RETRIEVED_DATE = "2026-10-26"
OFFERS = ("Fixed price", "Index plus adder", "Block plus index")


def check_assumptions():
    """Stop early if an edited assumption could make the model misleading."""
    if len(LOAD_BY_HOUR_MW) != 24:
        raise ValueError("Give one load for each of the 24 hours in a day.")
    values = (
        *LOAD_BY_HOUR_MW, INDEX_ADDER_USD_PER_MWH,
        BLOCK_MW, CAPACITY_ALLOCATED_MW,
        CAPACITY_USD_PER_MW_DAY, TRANSMISSION_BILLING_MW,
        TRANSMISSION_USD_PER_MW_DAY, ANCILLARY_USD_PER_MWH,
        RISK_PREMIUM_USD_PER_MWH, SUPPLIER_MARGIN_PERCENT,
    )
    if any(not math.isfinite(value) or value < 0 for value in values):
        raise ValueError("Assumed loads and rates must be finite and nonnegative.")
    if min(LOAD_BY_HOUR_MW) < BLOCK_MW:
        raise ValueError("This example requires each hourly load to cover the fixed block.")
    if sum(LOAD_BY_HOUR_MW) == 0:
        raise ValueError("The customer must use some electricity.")


def expected_utc_hours():
    """Generate physical hours from Eastern local date boundaries."""
    if END_DATE < START_DATE:
        raise ValueError("End date must not precede start date.")
    first = datetime.combine(START_DATE, datetime.min.time(), EASTERN).astimezone(timezone.utc)
    end = datetime.combine(END_DATE + timedelta(days=1), datetime.min.time(), EASTERN).astimezone(timezone.utc)
    return [first + timedelta(hours=i) for i in range(int((end - first).total_seconds() / 3600))]


def parse_export_time(value):
    for fmt in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    raise ValueError(f"Unrecognized timestamp: {value}")


def read_pjm_prices():
    """Use UTC as authoritative so both repeated fall-back hours survive."""
    reader = csv.DictReader(StringIO((DATA_DIR / "pjm_prices.csv").read_text(encoding="utf-8-sig").strip()))
    required = {"datetime_beginning_utc", "datetime_beginning_ept", "pnode_id", "pnode_name", "type", "total_lmp_da", "row_is_current"}
    if not required.issubset(reader.fieldnames or []):
        raise ValueError("PJM CSV is missing required columns.")
    expected = expected_utc_hours()
    expected_set = set(expected)
    prices_by_utc = {}
    for row in reader:
        if row["pnode_id"] != NODE_ID or row["pnode_name"] != NODE_NAME or row["type"] != "HUB":
            raise ValueError("PJM CSV must contain only AEP-DAYTON HUB.")
        if row["row_is_current"].strip().lower() != "true":
            raise ValueError("PJM CSV contains an outdated price version.")
        utc = parse_export_time(row["datetime_beginning_utc"]).replace(tzinfo=timezone.utc)
        local = utc.astimezone(EASTERN)
        if local.replace(tzinfo=None) != parse_export_time(row["datetime_beginning_ept"]):
            raise ValueError("PJM local timestamp disagrees with UTC.")
        if utc.minute or utc.second:
            raise ValueError("PJM price is not on an exact hour.")
        price = float(row["total_lmp_da"])
        if not math.isfinite(price):
            raise ValueError("Invalid PJM price.")
        if utc not in expected_set:
            continue
        if utc in prices_by_utc:
            raise ValueError(f"Duplicate PJM hour: {utc}")
        prices_by_utc[utc] = {"time_ept": local, "time_utc": utc, "price": price}
    missing = expected_set - set(prices_by_utc)
    if missing:
        raise ValueError(f"PJM data missing {len(missing)} hours; first: {min(missing)}")
    return [prices_by_utc[hour] for hour in expected]


def read_miso_prices(pjm_prices):
    """Match fixed-EST hour-ending MISO prices to PJM physical UTC hours."""
    text = (DATA_DIR / "miso_prices.csv").read_text(encoding="utf-8-sig")
    reader = csv.DictReader(StringIO(text.strip()))
    if reader.fieldnames != ["market_date"] + [f"HE {hour}" for hour in range(1, 25)]:
        raise ValueError("MISO CSV needs market_date and HE 1 through HE 24.")
    prices_by_utc = {}
    report_dates = set()
    for row in reader:
        report_date = date.fromisoformat(row["market_date"])
        if report_date in report_dates:
            raise ValueError("Duplicate MISO report date.")
        report_dates.add(report_date)
        start = datetime.combine(report_date, datetime.min.time(), MISO_EST)
        for hour in range(24):
            utc = (start + timedelta(hours=hour)).astimezone(timezone.utc)
            price = float(row[f"HE {hour + 1}"])
            if not math.isfinite(price):
                raise ValueError("Invalid MISO price.")
            if utc in prices_by_utc:
                raise ValueError("Duplicate MISO UTC hour.")
            prices_by_utc[utc] = price
    missing = {row["time_utc"] for row in pjm_prices} - set(prices_by_utc)
    if missing:
        raise ValueError(f"MISO data missing {len(missing)} matching hours; first: {min(missing)}")
    return [dict(row, price=prices_by_utc[row["time_utc"]]) for row in pjm_prices]


def energy_metrics(prices):
    """Energy = load (MW) x time (hours); cost = energy x hourly LMP."""
    mwh = 0.0
    energy_cost = 0.0
    for row in prices:
        load_mw = LOAD_BY_HOUR_MW[row["time_ept"].hour]
        hourly_mwh = load_mw * 1.0
        mwh += hourly_mwh
        energy_cost += hourly_mwh * row["price"]
    average_load = mwh / len(prices)  # Each price covers one hour.
    peak_load = max(LOAD_BY_HOUR_MW)
    return {
        "mwh": mwh,
        "energy_cost": energy_cost,
        "average_load_mw": average_load,
        "peak_load_mw": peak_load,
        "load_factor_percent": average_load / peak_load * 100,
        "paid_price_usd_per_mwh": energy_cost / mwh,
    }


def cost_stack(day_metrics, days=1):
    """Build a period cost stack; days means calendar billing days."""
    energy = day_metrics["energy_cost"]
    mwh = day_metrics["mwh"]
    charges = {
        "Historical hub-priced energy": energy,
        "Assumed capacity": CAPACITY_ALLOCATED_MW * CAPACITY_USD_PER_MW_DAY * days,
        "Assumed transmission": TRANSMISSION_BILLING_MW * TRANSMISSION_USD_PER_MW_DAY * days,
        "Assumed ancillary services": mwh * ANCILLARY_USD_PER_MWH,
        "Assumed risk premium": mwh * RISK_PREMIUM_USD_PER_MWH,
    }
    subtotal = sum(charges.values())
    charges["Assumed supplier margin"] = subtotal * SUPPLIER_MARGIN_PERCENT / 100
    return charges


def common_nonenergy_cost(mwh, days):
    """Pass-through charges used equally for every sample contract."""
    return (
        CAPACITY_ALLOCATED_MW * CAPACITY_USD_PER_MW_DAY * days
        + TRANSMISSION_BILLING_MW * TRANSMISSION_USD_PER_MW_DAY * days
        + mwh * ANCILLARY_USD_PER_MWH
    )


def compare_contracts(prices, rates, market_multiplier=1.0):
    """Apply the same hourly demand to three fictional supply offers."""
    energy_costs = {offer: 0.0 for offer in OFFERS}
    total_mwh = 0.0
    for row in prices:
        load_mw = LOAD_BY_HOUR_MW[row["time_ept"].hour]
        mwh = load_mw * 1.0
        market_price = row["price"] * market_multiplier
        block_mwh = BLOCK_MW * 1.0
        exposed_mwh = mwh - block_mwh
        energy_costs["Fixed price"] += mwh * rates["fixed"]
        energy_costs["Index plus adder"] += (
            mwh * (market_price + rates["adder"])
        )
        energy_costs["Block plus index"] += (
            block_mwh * rates["block"]
            + exposed_mwh * (market_price + rates["adder"])
        )
        total_mwh += mwh

    days = len({row["time_ept"].date() for row in prices})
    pass_through = common_nonenergy_cost(total_mwh, days)
    # The assumed adder is included in the benchmark contract rates.
    # Do not add the cost stack's separate risk and margin again.
    totals = {offer: energy_costs[offer] + pass_through for offer in OFFERS}
    return {"mwh": total_mwh, "pass_through": pass_through, "totals": totals}


def draw_daily_chart(contract_daily, regional_daily, monthly=False):
    """Show energy benchmarks and contract offers for both markets."""
    chart_path = Path(__file__).with_name("energy_cost_to_serve_chart.svg")
    dates = [day for day, _, _ in regional_daily]
    for market in ("PJM", "MISO"):
        if [day for day, _ in contract_daily[market]] != dates:
            raise ValueError("All chart series must cover the same dates.")
    width, height = 1010, 1120
    left, right = 110, 55
    plot_width = width - left - right

    def x(index):
        return left + plot_width * index / max(1, len(dates) - 1)

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        'font-family="Arial, sans-serif" role="img" '
        'aria-label="PJM and MISO energy benchmarks and sample contract costs">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<text x="110" y="36" font-size="21" font-weight="700" fill="#1f2933">'
        '2025: one load profile, two regional price series</text>',
    ]

    def add_panel(title, title_y, plot_top, plot_bottom, series):
        """Draw a panel with its own scale, so one series cannot clip another."""
        svg.append(f'<text x="{left}" y="{title_y}" font-size="16" '
                   f'font-weight="700" fill="#1f2933">{title}</text>')
        for index, (label, color, dash, _) in enumerate(series):
            xx = left + 275 * index
            yy = title_y + 30
            svg.append(f'<line x1="{xx}" x2="{xx + 25}" y1="{yy}" y2="{yy}" '
                       f'stroke="{color}" stroke-width="3" stroke-dasharray="{dash}"/>')
            svg.append(f'<text x="{xx + 32}" y="{yy + 4}" font-size="13" '
                       f'fill="#1f2933">{label}</text>')

        all_values = [value for _, _, _, values in series for value in values]
        low, high = min(all_values), max(all_values)
        padding = max((high - low) * 0.12, high * 0.03, 1000)
        low = min(0, low - padding)
        high += padding

        def y(value):
            return plot_bottom - (value - low) / (high - low) * (plot_bottom - plot_top)

        for tick in range(5):
            value = low + (high - low) * tick / 4
            yy = y(value)
            svg.append(f'<line x1="{left}" x2="{width - right}" '
                       f'y1="{yy:.1f}" y2="{yy:.1f}" stroke="#e3e8ee"/>')
            svg.append(f'<text x="{left - 10}" y="{yy + 4:.1f}" '
                       f'text-anchor="end" font-size="12" fill="#617080">'
                       f'${value / 1000:,.0f}k</text>')
        for index, day in enumerate(dates):
            svg.append(f'<text x="{x(index):.1f}" y="{plot_bottom + 24}" '
                       f'text-anchor="middle" font-size="12" fill="#1f2933">'
                       f'{day.strftime("%b" if monthly else "%b %d")}</text>')
        for label, color, dash, values in series:
            points = " ".join(f"{x(i):.1f},{y(value):.1f}"
                              for i, value in enumerate(values))
            svg.append(f'<polyline points="{points}" fill="none" '
                       f'stroke="{color}" stroke-width="3" stroke-dasharray="{dash}"/>')
            for index, value in enumerate(values):
                svg.append(f'<circle cx="{x(index):.1f}" cy="{y(value):.1f}" r="5" '
                           f'fill="{color}" stroke="white" stroke-width="2"><title>'
                           f'{label}, {dates[index]}: ${value:,.2f}</title></circle>')

    add_panel("Historical hub-priced energy only", 76, 140, 315, (
        ("PJM AEP-DAYTON", "#0072B2", "", [a["energy_cost"] for _, a, _ in regional_daily]),
        ("MISO INDIANA.HUB", "#B26500", "7 4", [b["energy_cost"] for _, _, b in regional_daily]),
    ))
    for market, title_y, plot_top, plot_bottom in (
        ("PJM", 407, 475, 665),
        ("MISO", 757, 825, 1015),
    ):
        add_panel(
            f"Illustrative {market} supplier offers",
            title_y,
            plot_top,
            plot_bottom,
            tuple(
                (
                    offer,
                    color,
                    dash,
                    [
                        result["totals"][offer]
                        for _, result in contract_daily[market]
                    ],
                )
                for offer, color, dash in (
                    ("Fixed price", "#0072B2", ""),
                    ("Index plus adder", "#B26500", "7 4"),
                    ("Block plus index", "#008A67", "2 4"),
                )
            ),
        )

    svg.append(
        '<text x="110" y="1070" font-size="12" fill="#617080">'
        'Energy benchmarks use matched hours and identical assumed demand.'
        '</text>'
    )
    svg.append(
        '<text x="110" y="1092" font-size="12" fill="#617080">'
        'Rates use same-period historical averages; not supplier quotes. Other rates are assumed.'
        '</text>'
    )
    svg.append('</svg>')
    chart_path.write_text("\n".join(svg), encoding="utf-8")
    return chart_path

def benchmark_rates(prices):
    metrics = energy_metrics(prices)
    simple_average = sum(row["price"] for row in prices) / len(prices)

    return {
        "fixed": (
            metrics["paid_price_usd_per_mwh"]
            + INDEX_ADDER_USD_PER_MWH
        ),
        "block": simple_average + INDEX_ADDER_USD_PER_MWH,
        "adder": INDEX_ADDER_USD_PER_MWH,
    }

# Basis: Simulation design choice; no convergence claim.
TRIALS = 10_000
# Basis: Fixed solely for repeatability.
SEED = 2025
# Basis: Weekly bootstrap retains short sequences; not a calibrated optimal block length.
BLOCK_DAYS = 7
# Basis: Illustrative annual price shock, not estimated historical volatility.
PRICE_SIGMA = 0.15
# Basis: Illustrative annual load forecast error, not measured.
LOAD_SIGMA = 0.05
# Basis: Demonstration guardrail; avoids extreme scenarios and below-block loads in Monte Carlo.
LOAD_CLIP = (0.90, 1.10)
COLORS = {"Fixed price": "#0072B2", "Index plus adder": "#B26500", "Block plus index": "#008A67"}


def daily_aggregates(prices):
    """Per local day: hours, MWh, sum(MWh*price), sum(price). Costs are linear in these."""
    days = {}
    for row in prices:
        d = days.setdefault(row["time_ept"].date(), [0, 0.0, 0.0, 0.0])
        mwh = LOAD_BY_HOUR_MW[row["time_ept"].hour]
        d[0] += 1
        d[1] += mwh
        d[2] += mwh * row["price"]
        d[3] += row["price"]
    return [days[k] for k in sorted(days)]


def year_costs(aggs, rates, picks, price_mult, load_mult):
    """Annual energy cost and contract totals for one resampled year."""
    hours = sum(aggs[i][0] for i in picks)
    mwh = sum(aggs[i][1] for i in picks)
    e = sum(aggs[i][2] for i in picks)
    sum_p = sum(aggs[i][3] for i in picks)
    block_mwh = BLOCK_MW * hours
    load_mwh = mwh * load_mult
    market = price_mult * load_mult * e
    pass_through = common_nonenergy_cost(load_mwh, len(picks))
    adder = rates["adder"]
    energy = {
        "Fixed price": load_mwh * rates["fixed"],
        "Index plus adder": market + adder * load_mwh,
        "Block plus index": block_mwh * rates["block"]
        + price_mult * (load_mult * e - BLOCK_MW * sum_p)
        + adder * (load_mwh - block_mwh),
    }
    totals = {o: energy[o] + pass_through for o in OFFERS}
    return market, totals


def draw_picks(rng, n_days):
    picks = []
    while len(picks) < n_days:
        start = rng.randrange(n_days)
        picks.extend((start + k) % n_days for k in range(BLOCK_DAYS))
    return picks[:n_days]


def percentile(sorted_values, p):
    return sorted_values[min(len(sorted_values) - 1, int(p / 100 * len(sorted_values)))]


def histogram_path(values, lo, hi, bins, x, y):
    """Step-free smooth outline of a density histogram."""
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in values:
        if lo <= v <= hi:  # trimmed tails are dropped, not piled into the end bins
            counts[min(bins - 1, int((v - lo) / width))] += 1
    top = max(counts)
    return " ".join(f"{x(lo + width * (i + 0.5)):.1f},{y(c / top):.1f}" for i, c in enumerate(counts))


def draw_mc_chart(sim, observed_diff, path):
    width, left, right = 1010, 80, 40
    plot_w = width - left - right
    panels = [
        ("PJM AEP-DAYTON: annual cost by structure", "PJM", 100, 270),
        ("MISO INDIANA.HUB: annual cost by structure", "MISO", 390, 560),
    ]
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 1000" '
        'font-family="Arial, sans-serif" role="img" aria-label="Monte Carlo annual cost distributions">',
        '<rect width="100%" height="100%" fill="white"/>',
        f'<text x="{left}" y="34" font-size="21" font-weight="700" fill="#1f2933">'
        f'Monte Carlo: {TRIALS:,} synthetic years from 2025 prices</text>',
    ]

    def panel(title, title_y, top, bottom, groups, fmt, ref=None):
        svg.append(f'<text x="{left}" y="{title_y}" font-size="16" font-weight="700" fill="#1f2933">{title}</text>')
        allv = sorted(v for _, _, vals in groups for v in vals)
        lo, hi = percentile(allv, 0.5), percentile(allv, 99.5)  # trim outlier tails
        pad = (hi - lo) * 0.05 or 1
        lo, hi = lo - pad, hi + pad

        def x(v):
            return left + plot_w * (v - lo) / (hi - lo)

        def y(density):
            return bottom - density * (bottom - top)

        for i, (label, color, vals) in enumerate(groups):
            xx = left + 250 * i
            svg.append(f'<line x1="{xx}" x2="{xx + 25}" y1="{title_y + 22}" y2="{title_y + 22}" stroke="{color}" stroke-width="3"/>')
            svg.append(f'<text x="{xx + 32}" y="{title_y + 26}" font-size="13" fill="#1f2933">{label}</text>')
            # Zero-variance series would be a single spike; widen the bins to the shared range instead.
            svg.append(f'<polyline points="{histogram_path(vals, lo, hi, 60, x, y)}" fill="none" stroke="{color}" stroke-width="2.5"/>')
        svg.append(f'<line x1="{left}" x2="{width - right}" y1="{bottom}" y2="{bottom}" stroke="#617080"/>')
        for t in range(5):
            v = lo + (hi - lo) * t / 4
            svg.append(f'<text x="{x(v):.1f}" y="{bottom + 20}" text-anchor="middle" font-size="12" fill="#617080">{fmt(v)}</text>')
        if ref is not None and lo <= ref[0] <= hi:
            svg.append(f'<line x1="{x(ref[0]):.1f}" x2="{x(ref[0]):.1f}" y1="{top}" y2="{bottom}" stroke="#c0392b" stroke-width="2" stroke-dasharray="6 4"/>')
            svg.append(f'<text x="{x(ref[0]) + 6:.1f}" y="{top + 12}" font-size="12" fill="#c0392b">{ref[1]}</text>')

    money_m = lambda v: f"-${-v / 1e6:,.1f}M" if v < 0 else f"${v / 1e6:,.1f}M"
    for title, market, top, bottom in panels:
        panel(title, top - 34, top + 30, bottom, [(o, COLORS[o], sim["totals"][market][o]) for o in OFFERS], money_m)
    panel("MISO minus PJM annual difference (index = market energy difference)", 650, 710, 900, [
        (o, COLORS[o], sim["diff"][o]) for o in OFFERS
    ], money_m, ref=(observed_diff, f"2025 observed {money_m(observed_diff)}"))
    svg.append(f'<text x="{left}" y="950" font-size="12" fill="#617080">Axes trim the 0.5% tails. Fixed-price spread comes from demand variation only. Rates are 2025 hindsight benchmarks; shocks are assumptions.</text>')
    svg.append('</svg>')
    path.write_text("\n".join(svg), encoding="utf-8")


def run_monte_carlo(markets, rates):
    """Simulate annual cost per structure and place it against the MISO - PJM energy difference."""
    aggs = {k: daily_aggregates(v) for k, v in markets.items()}
    n_days = len(aggs["PJM"])
    observed = {k: energy_metrics(v)["energy_cost"] for k, v in markets.items()}
    observed_diff = observed["MISO"] - observed["PJM"]

    # Self-check: no shock, every day once == the deterministic annual totals.
    base = list(range(n_days))
    for k in markets:
        _, totals = year_costs(aggs[k], rates[k], base, 1.0, 1.0)
        want = compare_contracts(markets[k], rates[k])["totals"]
        assert all(math.isclose(totals[o], want[o], abs_tol=0.01) for o in OFFERS), f"{k} baseline mismatch"

    rng = random.Random(SEED)
    sim = {"totals": {k: {o: [] for o in OFFERS} for k in markets},
           "diff": {o: [] for o in OFFERS}, "diff_energy": []}
    for _ in range(TRIALS):
        picks = draw_picks(rng, n_days)
        price_mult = math.exp(rng.gauss(-PRICE_SIGMA ** 2 / 2, PRICE_SIGMA))
        load_mult = min(max(rng.gauss(1.0, LOAD_SIGMA), LOAD_CLIP[0]), LOAD_CLIP[1])
        res = {k: year_costs(aggs[k], rates[k], picks, price_mult, load_mult) for k in markets}
        for k, (_, totals) in res.items():
            for o in OFFERS:
                sim["totals"][k][o].append(totals[o])
        sim["diff_energy"].append(res["MISO"][0] - res["PJM"][0])
        for o in OFFERS:
            sim["diff"][o].append(res["MISO"][1][o] - res["PJM"][1][o])

    def usd(v):
        return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"

    def line(label, vals):
        s = sorted(vals)
        cells = (statistics.fmean(s), percentile(s, 5), percentile(s, 50), percentile(s, 95), statistics.pstdev(s))
        print(f"  {label:<20} " + " ".join(f"{usd(c):>14}" for c in cells))

    head = f"  {'':<20} " + " ".join(f"{h:>14}" for h in ("Mean", "P5", "P50", "P95", "Std dev"))
    print(f"\nMONTE CARLO: {TRIALS:,} SYNTHETIC YEARS (seed {SEED})")
    print(f"  {BLOCK_DAYS}-day block bootstrap of 2025 days, same days in both markets;")
    print(f"  price-level sigma {PRICE_SIGMA:.0%}, demand-level sigma {LOAD_SIGMA:.0%} (assumptions).")
    print(f"  Anchor: observed 2025 MISO - PJM energy difference = {usd(observed_diff)}"
          f" (PJM {usd(observed['PJM'])}, MISO {usd(observed['MISO'])}).")
    for k in markets:
        print(f"\nSIMULATED ANNUAL TOTAL COST, {k}\n{head}")
        for o in OFFERS:
            line(o, sim["totals"][k][o])
    print(f"\nSIMULATED MISO - PJM ANNUAL DIFFERENCE\n{head}")
    line("Energy only", sim["diff_energy"])
    for o in OFFERS:
        line(o, sim["diff"][o])
    below = sum(d < 0 for d in sim["diff_energy"]) / TRIALS
    print(f"  MISO energy cost less than PJM in {below:.1%} of trials.")
    print("  Rates are 2025 hindsight benchmarks; shocks are not forecasts.")
    chart = Path(__file__).with_name("monte_carlo_chart.svg")
    draw_mc_chart(sim, observed_diff, chart)
    print(f"Monte Carlo chart saved to: {chart}")


# Gas, capacity, and peak-load sensitivity reports.
ROOT = Path(__file__).resolve().parent
# Basis: Historical EIA 2025 Henry Hub average; GAS_SOURCE.
BASE_GAS_USD_PER_MMBTU = 3.52
# Basis: Rounded from EIA tested gas combined-cycle reference: 7.535 in 2025.
HEAT_RATE_MMBTU_PER_MWH = 7.5
# Basis: Uncalibrated attenuation; not a measured gas-generation share or elasticity.
GAS_RESPONSE_FACTOR = 0.6
# Basis: Illustrative operational reduction; feasibility and costs unverified.
FLEX_REDUCTION = 0.2
# Basis: Limited peak-response scenario; events selected retrospectively from EIA demand.
PEAK_HOURS = 10
GAS_SOURCE = 'https://www.eia.gov/todayinenergy/detail.php?id=66984'
LOAD_SOURCE = 'https://www.eia.gov/electricity/gridmonitor/dashboard/electric_overview/US48/US48'
SCENARIOS = [('baseline', 'Baseline: inflexible load', 0.0, 1.0, False, 0.0), ('gas_low', 'Gas price -30%', -0.3, 1.0, False, 0.0), ('gas_high', 'Gas price +30%', 0.3, 1.0, False, 0.0), ('capacity_low', 'Capacity price -50%', 0.0, 0.5, False, 0.0), ('capacity_high', 'Capacity price +50%', 0.0, 1.5, False, 0.0), ('flex_energy', 'Flexible: energy savings only', 0.0, 1.0, True, 0.0), ('flex_capacity', 'Flexible + assumed capacity benefit', 0.0, 1.0, True, 0.2), ('combined_low', 'Gas -30%, capacity -50%, flexible*', -0.3, 0.5, True, 0.2), ('combined_high', 'Gas +30%, capacity +50%, inflexible', 0.3, 1.5, False, 0.0)]

def peak_hours(markets):
    """Rank available EIA-930 demand; convert hour-ending to interval-start UTC."""
    allowed = {row['time_utc'] for row in markets['PJM']}
    observed = {m: {} for m in markets}
    quality = {m: Counter() for m in markets}
    with (DATA_DIR / 'system_load_2025.csv').open(newline='', encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            market = row['market']
            if market not in observed:
                continue
            end = datetime.strptime(row['utc_hour_ending'], '%m/%d/%Y %I:%M:%S %p').replace(tzinfo=timezone.utc)
            start = end - timedelta(hours=1)
            if start not in allowed:
                continue
            if start in observed[market]:
                raise ValueError('Duplicate system-load hour.')
            quality[market][row['demand_source']] += 1
            if row['system_load_mw'].strip():
                value = float(row['system_load_mw'])
                if not math.isfinite(value) or value <= 0:
                    raise ValueError('Invalid system-load value.')
                observed[market][start] = (value, row['demand_source'])
    selected = {}
    events = []
    for market, prices in markets.items():
        values = observed[market]
        if len(values) < len(allowed) - 1:
            raise ValueError(f'Too many missing system-load hours for {market}.')
        chosen = sorted(values, key=lambda t: (-values[t][0], t))[:PEAK_HOURS]
        if len(chosen) != PEAK_HOURS:
            raise ValueError('Insufficient system peaks.')
        selected[market] = set(chosen)
        price_by_time = {r['time_utc']: r for r in prices}
        for rank, utc in enumerate(chosen, 1):
            row = price_by_time[utc]
            load = LOAD_BY_HOUR_MW[row['time_ept'].hour]
            events.append({'market': market, 'rank': rank, 'utc_hour_start': utc.isoformat(), 'eastern_hour_start': row['time_ept'].isoformat(), 'system_load_mw': values[utc][0], 'demand_source': values[utc][1], 'customer_load_before_mw': load, 'customer_load_after_mw': load * (1 - FLEX_REDUCTION), 'curtailed_mwh': load * FLEX_REDUCTION})
    return (selected, events, {m: dict(c) for m, c in quality.items()})

def scenario_cost(prices, rates, peaks, gas_change=0.0, capacity_multiplier=1.0, flexible=False, capacity_allocation_reduction=0.0):
    """Fixed/block hedge prices stay locked; floating purchases and surplus sales move."""
    if not -1 <= gas_change or capacity_multiplier < 0 or (not 0 <= capacity_allocation_reduction <= 1):
        raise ValueError('Invalid scenario inputs.')
    if not flexible and capacity_allocation_reduction:
        raise ValueError('Capacity allocation benefit requires the flexible case.')
    delta_price = BASE_GAS_USD_PER_MMBTU * gas_change * HEAT_RATE_MMBTU_PER_MWH * GAS_RESPONSE_FACTOR
    energy = {offer: 0.0 for offer in OFFERS}
    mwh = 0.0
    curtailed = 0.0
    wholesale = 0.0
    excess_sold = 0.0
    for row in prices:
        load = LOAD_BY_HOUR_MW[row['time_ept'].hour]
        used = load * (1 - FLEX_REDUCTION) if flexible and row['time_utc'] in peaks else load
        curtailed += load - used
        mwh += used
        price = row['price'] + delta_price
        wholesale += used * price
        remainder = used - BLOCK_MW
        bought = max(remainder, 0.0)
        surplus = max(-remainder, 0.0)
        excess_sold += surplus
        energy['Fixed price'] += used * rates['fixed']
        energy['Index plus adder'] += used * (price + rates['adder'])
        energy['Block plus index'] += BLOCK_MW * rates['block'] + bought * (price + rates['adder']) - surplus * price
    days = len({row['time_ept'].date() for row in prices})
    capacity_mw = CAPACITY_ALLOCATED_MW * (1 - capacity_allocation_reduction)
    capacity_rate = CAPACITY_USD_PER_MW_DAY * capacity_multiplier
    capacity = capacity_mw * capacity_rate * days
    transmission = TRANSMISSION_BILLING_MW * TRANSMISSION_USD_PER_MW_DAY * days
    ancillary = mwh * ANCILLARY_USD_PER_MWH
    pass_through = capacity + transmission + ancillary
    return {'totals': {o: energy[o] + pass_through for o in OFFERS}, 'energy': energy, 'mwh': mwh, 'curtailed_mwh': curtailed, 'wholesale_energy_cost': wholesale, 'capacity_cost': capacity, 'capacity_mw': capacity_mw, 'capacity_rate': capacity_rate, 'transmission_cost': transmission, 'ancillary_cost': ancillary, 'pass_through': pass_through, 'gas_price': BASE_GAS_USD_PER_MMBTU * (1 + gas_change), 'lmp_shift': delta_price, 'excess_block_sold_mwh': excess_sold}

def tornado_svg(results, offers=None):
    offers = list(OFFERS if offers is None else offers)
    drivers = [('Gas price -/+30%', 'gas_low', 'gas_high'), ('Capacity price -/+50%', 'capacity_low', 'capacity_high'), ('Flexible: energy only', 'flex_energy', 'baseline'), ('Flexible + capacity*', 'flex_capacity', 'baseline')]
    all_deltas = [r['annual_total_usd'] - r['baseline_total_usd'] for r in results if r['scenario_id'] in {s for _, a, b in drivers for s in (a, b)}]
    span = max((abs(d) for d in all_deltas)) * 1.12 or 1
    width = 1400
    height = 135 + 340 * len(offers)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="2025 annual contract cost sensitivity tornado chart" font-family="Arial,sans-serif">', '<rect width="100%" height="100%" fill="#ffffff"/>', '<text x="30" y="30" font-size="23" font-weight="700" fill="#172b3a">2025 annual cost sensitivity: PJM and MISO</text>', '<text x="30" y="54" font-size="14" fill="#526674">One input at a time; change from inflexible baseline. Contract energy rates remain locked.</text>', '<rect x="30" y="69" width="15" height="10" fill="#0072B2"/><text x="51" y="79" font-size="12">Lower-cost endpoint</text>', '<rect x="220" y="69" width="15" height="10" fill="#B26500"/><text x="241" y="79" font-size="12">Higher-cost endpoint / baseline</text>']
    lookup = {(r['market'], r['contract'], r['scenario_id']): r for r in results}
    for row_index, offer in enumerate(offers):
        top = 110 + row_index * 340
        for column, market in enumerate(('PJM', 'MISO')):
            left = 30 + column * 695
            plot_left, plot_right = (left + 215, left + 645)
            zero = (plot_left + plot_right) / 2

            def x(value):
                return zero + value / span * (plot_right - plot_left) / 2
            base = lookup[market, offer, 'baseline']['annual_total_usd']
            parts.append(f'<text x="{left}" y="{top}" font-size="17" font-weight="700" fill="#172b3a">{market} | {escape(offer)}</text>')
            parts.append(f'<text x="{left}" y="{top + 21}" font-size="12" fill="#526674">Baseline ${base / 1000000.0:,.3f} million/year</text>')
            items = []
            for label, low, high in drivers:
                deltas = [lookup[market, offer, s]['annual_total_usd'] - base for s in (low, high)]
                items.append((label, min(deltas), max(deltas)))
            items.sort(key=lambda a: a[2] - a[1], reverse=True)
            for j, (label, low, high) in enumerate(items):
                y = top + 60 + j * 42
                parts.append(f'<text x="{left}" y="{y + 5}" font-size="13" fill="#243b49">{escape(label)}</text>')
                for endpoint, color in ((low, '#0072B2'), (high, '#B26500')):
                    if abs(endpoint) < 0.005:
                        continue
                    start = min(x(endpoint), zero)
                    length = max(abs(x(endpoint) - zero), 1)
                    parts.append(f'<rect x="{start:.2f}" y="{y - 9}" width="{length:.2f}" height="18" fill="{color}"><title>{escape(label)}: ${endpoint:,.2f}/year</title></rect>')
                parts.append(f'<text x="{plot_right}" y="{y + 21}" text-anchor="end" font-size="11" fill="#526674">${low / 1000000.0:+.3f}m to ${high / 1000000.0:+.3f}m</text>')
            parts.append(f'<line x1="{zero}" y1="{top + 42}" x2="{zero}" y2="{top + 226}" stroke="#687e8c"/>')
            for fraction in (-1, -0.5, 0, 0.5, 1):
                value = fraction * span
                parts.append(f'<text x="{x(value):.1f}" y="{top + 248}" text-anchor="middle" font-size="11" fill="#526674">{value / 1000000.0:+.1f}</text>')
            parts.append(f'<text x="{zero}" y="{top + 272}" text-anchor="middle" font-size="12" fill="#243b49">Change in annual cost (USD millions)</text>')
    parts += [f'<text x="30" y="{height - 33}" font-size="12" fill="#526674">*Capacity benefit is a hypothetical 20% allocation reduction; not a verified tariff entitlement.</text>', f'<text x="30" y="{height - 14}" font-size="12" fill="#526674">Sources: 2025 PJM/MISO hourly LMPs, EIA-930 load; gas linkage and non-energy charges are modeling assumptions.</text>', '</svg>']
    return '\n'.join(parts)

def write_report(results, events, quality):
    svgs = {offer: tornado_svg(results, [offer]) for offer in OFFERS}
    fmt = lambda n: f'${n:,.0f}'

    def body(offer):
        lookup = {(r['scenario_id'], r['market']): r for r in results if r['contract'] == offer}
        rows = []
        for scenario_id, label, *_ in SCENARIOS:
            p = lookup[scenario_id, 'PJM']
            m = lookup[scenario_id, 'MISO']
            rows.append(f"<tr><th>{escape(label)}</th><td>{fmt(p['annual_total_usd'])}</td><td>{fmt(p['change_from_baseline_usd'])}</td><td>{fmt(m['annual_total_usd'])}</td><td>{fmt(m['change_from_baseline_usd'])}</td></tr>")
        return '<table><caption>2025 annual customer contract costs (USD); changes versus the same contract’s baseline</caption><thead><tr><th>Scenario</th><th>PJM total</th><th>PJM change</th><th>MISO total</th><th>MISO change</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>'
    blocks = ''.join((f"""<section class="offer" id="offer-{i}" {('hidden' if i else '')}><h2>{escape(offer)}</h2>{svgs[offer]}<div class="scroll">{body(offer)}</div></section>""" for i, offer in enumerate(OFFERS)))
    missing = sum((c.get('missing', 0) for c in quality.values()))
    filled = sum((c.get('EIA adjusted/imputed', 0) for c in quality.values()))
    selected_filled = sum((e['demand_source'] != 'reported' for e in events))
    options = ''.join((f"""<option value="offer-{i}" {('selected' if i == 1 else '')}>{escape(o)}</option>""" for i, o in enumerate(OFFERS)))
    html = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>2025 PJM/MISO sensitivity analysis</title>\n<style>body{{font:16px/1.55 system-ui,sans-serif;margin:0;color:#172b3a;background:#f4f6f8}}main{{max-width:1260px;margin:auto;padding:32px}}h1{{font-size:30px;line-height:1.2}}h2{{font-size:22px}}.intro{{max-width:1000px}}.note{{border-left:3px solid #0072B2;padding:12px 18px;background:white}}select{{padding:9px;font:inherit}}svg{{width:100%;height:auto;background:white}}.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;background:white;font-size:14px}}caption{{text-align:left;padding:14px 0;font-weight:600}}th,td{{padding:11px 12px;border-bottom:1px solid #dce3e8;text-align:right;white-space:nowrap}}th:first-child{{text-align:left}}thead{{background:#e7edf2}}tbody th{{font-weight:500}}details{{margin:25px 0}}li{{margin-bottom:8px}}a{{color:#006a9e}}.small{{font-size:13px;color:#526674}}[hidden]{{display:none!important}}</style>\n<main><p><a href="model_assumptions.html">Assumptions and historical sources</a> · <a href="aep_dct_report.html">Ohio Power Company (AEP Ohio) tariff case study: minimum demand, ramp, exit and collateral</a></p><h1>What changes the annual electricity bill?</h1><p class="intro">2025 PJM AEP–Dayton Hub and MISO Indiana Hub. Gas ±30%, capacity ±50%, and 20% peak-hour curtailment. Dollar values are modeled customer contract costs, not supplier offers.</p>\n<div class="note"><strong>Read the two flexibility cases separately.</strong> Energy-only assumes no capacity savings. The second case adds a hypothetical capacity allocation reduction from 75 MW to 60 MW; it is an annualized future-billing scenario, not guaranteed 2025 savings.</div>\n<p><label for="offer">Contract: </label><select id="offer">{options}</select></p>{blocks}\n<details open><summary><strong>Assumptions and interpretation</strong></summary><ul>\n<li><strong>Gas linkage:</strong> 2025 Henry Hub reference $3.52/MMBtu; assumed heat rate 7.5 MMBtu/MWh and response factor 0.60. Change in LMP = gas-price change × 7.5 × 0.60. Thus ±30% gas produces an additive ±$4.752/MWh power-price stress, not ±30% LMP. This is an uncalibrated stress model, not a dispatch simulation.</li>\n<li><strong>Locked contracts:</strong> fixed and block benchmark rates stay at their baseline values. Gas shocks affect floating purchases and any block surplus resale. No extra supplier margin is added on top of the existing adder.</li>\n<li><strong>Capacity:</strong> assumed $200/MW-day becomes $100 or $300. Allocation stays 75 MW except in explicitly labeled capacity-benefit cases. Transmission remains unchanged.</li>\n<li><strong>Flexibility:</strong> reduce customer load 20% in each market’s ten highest available EIA system-demand hours, selected retrospectively. No rebound, lost-workload cost, implementation cost, or penalties are included. These are not tariff-specific coincident billing peaks. MISO and PJM capacity-allocation rules differ.</li>\n<li><strong>Load-data quality:</strong> {filled} EIA-filled observations and {missing} missing observation across both market-years; {selected_filled} selected peak events use EIA-filled values. Peaks are ranked from available data; missing hours are not fabricated.</li>\n<li><strong>Block contract:</strong> 70 MW remains committed. Any surplus is resold at shocked wholesale LMP, without an adder credit. This assumes resale is permitted and imposes no fee.</li>\n<li><strong>Retrospective rates:</strong> baseline fixed/block rates use the same year's average prices; annual baseline totals tie by construction. This study compares sensitivities, not achievable procurement savings.</li>\n<li><strong>Tornado:</strong> one input at a time, common axis scale. Combined cases in the table are deterministic stresses, not probability bounds.</li></ul></details>\n<p class="small">Source period: January–December 2025. <a href="{GAS_SOURCE}">EIA Henry Hub annual reference</a> · <a href="{LOAD_SOURCE}">EIA-930 demand</a> · <a href="https://www.pjm.com/markets-and-operations/etools/data-miner-2">PJM</a> · <a href="https://www.misoenergy.org/markets-and-operations/real-time--market-data/market-reports/">MISO</a>. Input provenance: data/system_load_2025_sources.json. Event details: energy_sensitivity_peak_hours.csv.</p></main>\n<script>const s=document.getElementById('offer');function show(){{document.querySelectorAll('.offer').forEach(e=>e.hidden=e.id!==s.value)}}s.addEventListener('change',show);show();</script></html>'''
    (ROOT / 'energy_sensitivity_report.html').write_text(html, encoding='utf-8')

def run_sensitivities(markets=None, rates=None):
    if markets is None:
        pjm = read_pjm_prices()
        markets = {'PJM': pjm, 'MISO': read_miso_prices(pjm)}
    if rates is None:
        rates = {m: benchmark_rates(p) for m, p in markets.items()}
    if not 0 <= GAS_RESPONSE_FACTOR <= 1 or HEAT_RATE_MMBTU_PER_MWH <= 0 or BASE_GAS_USD_PER_MMBTU <= 0:
        raise ValueError('Invalid gas linkage assumptions.')
    selected, events, quality = peak_hours(markets)
    baselines = {m: scenario_cost(p, rates[m], selected[m]) for m, p in markets.items()}
    for market, prices in markets.items():
        expected = compare_contracts(prices, rates[market])
        for offer in OFFERS:
            if not math.isclose(baselines[market]['totals'][offer], expected['totals'][offer], rel_tol=0, abs_tol=0.01):
                raise ValueError('Sensitivity baseline differs from main model.')
    results = []
    for scenario_id, label, gas, capacity, flex, allocation in SCENARIOS:
        for market, prices in markets.items():
            value = scenario_cost(prices, rates[market], selected[market], gas, capacity, flex, allocation)
            for offer in OFFERS:
                base = baselines[market]['totals'][offer]
                total = value['totals'][offer]
                results.append({'scenario_id': scenario_id, 'scenario': label, 'market': market, 'contract': offer, 'gas_change_percent': gas * 100, 'gas_reference_usd_per_mmbtu': value['gas_price'], 'lmp_shift_usd_per_mwh': value['lmp_shift'], 'capacity_price_change_percent': (capacity - 1) * 100, 'flexible_load': flex, 'assumed_capacity_allocation_reduction_percent': allocation * 100, 'capacity_allocation_mw': value['capacity_mw'], 'capacity_rate_usd_per_mw_day': value['capacity_rate'], 'mwh': value['mwh'], 'curtailed_mwh': value['curtailed_mwh'], 'contract_energy_cost_usd': value['energy'][offer], 'capacity_cost_usd': value['capacity_cost'], 'transmission_cost_usd': value['transmission_cost'], 'ancillary_cost_usd': value['ancillary_cost'], 'excess_block_sold_mwh': value['excess_block_sold_mwh'], 'baseline_total_usd': base, 'annual_total_usd': total, 'change_from_baseline_usd': total - base, 'change_from_baseline_percent': 100 * (total - base) / base})
    for filename, data in [('energy_sensitivity_scenarios.csv', results), ('energy_sensitivity_peak_hours.csv', events)]:
        with (ROOT / filename).open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    (ROOT / 'energy_sensitivity_tornado.svg').write_text(tornado_svg(results), encoding='utf-8')
    write_report(results, events, quality)
    assumptions = {'period': [str(START_DATE), str(END_DATE)], 'gas_reference_usd_per_mmbtu': BASE_GAS_USD_PER_MMBTU, 'gas_reference_source': GAS_SOURCE, 'assumed_heat_rate_mmbtu_per_mwh': HEAT_RATE_MMBTU_PER_MWH, 'assumed_response_factor': GAS_RESPONSE_FACTOR, 'peak_hours': PEAK_HOURS, 'curtailment_fraction': FLEX_REDUCTION, 'capacity_allocation_benefit_is_hypothetical': True, 'system_load_quality': quality, 'capacity_benefit_timing': 'Annualized prospective benefit, not retroactive 2025 billing savings', 'rates_held_constant': rates, 'curtailment_cost_usd_per_mwh': 0, 'rebound': False}
    (ROOT / 'energy_sensitivity_assumptions.json').write_text(json.dumps(assumptions, indent=2), encoding='utf-8')
    print('\nGAS, CAPACITY AND FLEXIBLE-LOAD SENSITIVITIES (2025)')
    print('  Gas +/-30% => LMP +/-$4.752/MWh under assumed heat rate and response.')
    print('  Capacity +/-50%; flexible load: -20% in 10 highest available system-demand hours.')
    print('  Energy-only and hypothetical capacity-allocation benefits reported separately.')
    print('  Curtailment/rebound costs excluded. Results are not tariff or supplier quotes.')
    print('  Scenario table:', ROOT / 'energy_sensitivity_scenarios.csv')
    print('  Tornado chart:', ROOT / 'energy_sensitivity_tornado.svg')
    print('  Readable report:', ROOT / 'energy_sensitivity_report.html')
    return results


# Historical Schedule DCT case study: original sheets effective July 23, 2025.
# Basis: Hypothetical new-site commitment matches customer peak.
DCT_CONTRACT_MW = 100.0
# Basis: Illustrative voltage, not a confirmed 100 MW connection design.
DCT_SERVICE_VOLTAGE = "primary"  # Explicit example, not a confirmed connection voltage.
DCT_2025_RATES = {
    "primary": {"distribution_usd_per_kw_month": 6.33, "customer_usd_per_month": 138.50},
    "secondary": {"distribution_usd_per_kw_month": 7.01, "customer_usd_per_month": 9.40},
    "transmission": {"distribution_usd_per_kw_month": 0.0, "customer_usd_per_month": 3600.0},
}
# Basis: Original DCT minimum commitments; ramp minimum is 85% of these agreed capacities.
DCT_RAMP_FRACTIONS = (0.50, 0.65, 0.80, 0.90)
DCT_SOURCE = "https://dam.assets.ohio.gov/image/upload/puco.ohio.gov/empliibrary/files/docketing/tariffs/Electric/Ohio%20Power%20dba%20AEP%20Ohio/PUCO%2021.pdf"
DCT_SUMMARY_SOURCE = "https://www.aepohio.com/company/about/rates/data-center-tariff/"
DCT_LOAD_SOURCE = "https://www.aepohio.com/company/news/view?releaseID=10753"


def dct_contract_floor(contract_mw):
    """Single-site New Load; affiliated-site allocation is outside this model."""
    if not math.isfinite(contract_mw) or contract_mw <= 25:
        raise ValueError("This DCT case study requires new contracted demand above 25 MW.")
    if contract_mw <= 75:
        return 15 + 0.85 * (contract_mw - 25)
    return min(57.5 + contract_mw - 75, 0.85 * contract_mw)


def dct_billing_demand(actual_mw, contract_mw, prior_billed_mw=(), ramp_fraction=None, energized=True):
    """Monthly demand in MW; hourly max is only a proxy for the 30-minute meter."""
    tier = dct_contract_floor(contract_mw)
    if not math.isfinite(actual_mw) or actual_mw < 0:
        raise ValueError("Actual demand must be finite and nonnegative.")
    history = list(prior_billed_mw)[-11:]
    if any(not math.isfinite(v) or v < 0 for v in history):
        raise ValueError("Invalid prior billing demand.")
    if ramp_fraction is not None and not 0 < ramp_fraction <= 1:
        raise ValueError("Invalid ramp commitment fraction.")
    ratchet = 0.85 * max(history, default=0.0)
    if not energized:
        floor = contract_mw
        rule = "Not energized: contract capacity"
    elif ramp_fraction is not None:
        floor = 0.85 * contract_mw * ramp_fraction
        rule = "Ramp: 85% of agreed ramp capacity"
    else:
        floor = max(tier, ratchet)
        rule = "Post-ramp: tiered contract floor / prior-11-month ratchet"
    billed = max(actual_mw, floor)
    return {"actual_mw": actual_mw, "contract_floor_mw": tier,
            "ratchet_mw": ratchet if energized and ramp_fraction is None else 0.0,
            "minimum_billing_mw": floor, "billed_mw": billed,
            "simple_85_percent_benchmark_mw": max(actual_mw, 0.85 * contract_mw),
            "binding": floor > actual_mw + 1e-9, "rule": rule}


def dct_distribution_component(billed_mw, voltage=None):
    voltage = DCT_SERVICE_VOLTAGE if voltage is None else voltage
    if voltage not in DCT_2025_RATES:
        raise ValueError("Unknown DCT service voltage.")
    rate = DCT_2025_RATES[voltage]
    return billed_mw * 1000 * rate["distribution_usd_per_kw_month"] + rate["customer_usd_per_month"]


def dct_supply_cost(prices, rates, load_scale=1.0, curtail_hours=()):
    """Existing supplier assumptions; no DCT floor on wholesale MWh or auction capacity."""
    if not 0 <= load_scale <= 1:
        raise ValueError("Tariff scenarios must use load scale between zero and one.")
    energy = {offer: 0.0 for offer in OFFERS}
    mwh = 0.0
    peak = 0.0
    for row in prices:
        load = LOAD_BY_HOUR_MW[row["time_ept"].hour] * load_scale
        if row["time_utc"] in curtail_hours:
            load *= 1 - FLEX_REDUCTION
        peak = max(peak, load)
        mwh += load
        price = row["price"]
        remainder = load - BLOCK_MW
        energy["Fixed price"] += load * rates["fixed"]
        energy["Index plus adder"] += load * (price + rates["adder"])
        energy["Block plus index"] += BLOCK_MW * rates["block"] + max(remainder, 0) * (price + rates["adder"]) - max(-remainder, 0) * price
    days = len({r["time_ept"].date() for r in prices})
    other = common_nonenergy_cost(mwh, days)
    return {"mwh": mwh, "actual_peak_mw": peak, "supplier_totals": {o: energy[o] + other for o in OFFERS}}


def dct_floor_chart():
    width, height = 1080, 560
    left, right, top, bottom = 90, 1040, 150, 440
    x = lambda value: left + value / 100 * (right - left)
    y = lambda value: bottom - value / 110 * (bottom - top)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" font-family="Arial,sans-serif" role="img" aria-label="Ohio Power Company (AEP Ohio) original 2025 DCT minimum billing demand for a 100 MW new facility">',
           '<rect width="100%" height="100%" fill="white"/>',
           '<text x="35" y="35" font-size="22" font-weight="700" fill="#172b3a">Ohio Power Company (AEP Ohio): DCT billing-demand floor</text>',
           '<text x="35" y="60" font-size="13" fill="#526674">100 MW hypothetical new facility | original July 23, 2025 rules | one-month illustration</text>']
    series=[("Metered-demand reference", "#0072B2", "", lambda a:a),
            ("Post-ramp: prior peak 100 MW", "#B26500", "", lambda a:dct_billing_demand(a,100,[100]*11)["billed_mw"]),
            ("Post-ramp: no prior peak", "#008A67", "6 4", lambda a:dct_billing_demand(a,100)["billed_mw"]),
            ("Ramp year 1: agreed 50 MW", "#6b7280", "3 4", lambda a:dct_billing_demand(a,100,ramp_fraction=.5)["billed_mw"])]
    for i,(label,color,dash,fn) in enumerate(series):
        xx=35+(i%2)*520;yy=88+(i//2)*27
        svg += [f'<line x1="{xx}" x2="{xx+27}" y1="{yy}" y2="{yy}" stroke="{color}" stroke-width="3" stroke-dasharray="{dash}"/>',f'<text x="{xx+35}" y="{yy+4}" font-size="12">{escape(label)}</text>']
    for tick in range(0,101,20):
        svg += [f'<line x1="{left}" x2="{right}" y1="{y(tick)}" y2="{y(tick)}" stroke="#e3e8ee"/>',f'<text x="{left-12}" y="{y(tick)+4}" text-anchor="end" font-size="12">{tick}</text>',f'<text x="{x(tick)}" y="{bottom+23}" text-anchor="middle" font-size="12">{tick}</text>']
    for label,color,dash,fn in series:
        points=' '.join(f'{x(a):.2f},{y(fn(a)):.2f}' for a in range(101))
        svg.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3" stroke-dasharray="{dash}"/>')
    svg += [f'<text x="{(left+right)/2}" y="490" text-anchor="middle" font-size="13">Actual monthly peak demand (MW; hourly proxy)</text>',
            '<text x="24" y="300" transform="rotate(-90 24 300)" text-anchor="middle" font-size="13">Billed monthly demand (MW)</text>',
            '<text x="35" y="520" font-size="12" fill="#526674">Source: original Schedule DCT sheets 223-1 to 223-7; multi-site allocation and actual 30-minute metering not modeled.</text>', '<text x="35" y="545" font-size="12" fill="#526674">85 MW lasts 11 months after the last 100 MW peak; then 82.5 MW if no new peak and actual demand stays lower.</text>', '</svg>']
    return '\n'.join(svg)


def dct_financial_commitments(voltage=None, ramp_years=4):
    """Partial distribution/customer components, not full contractual collateral or exit fee."""
    if ramp_years not in (0,1,2,3,4):
        raise ValueError("Ramp years must be an integer from 0 to 4.")
    prior = []
    minimums = []
    for index in range((ramp_years + 8) * 12):
        year = index // 12
        fraction = DCT_RAMP_FRACTIONS[year] if year < ramp_years else None
        demand = dct_billing_demand(0, DCT_CONTRACT_MW, prior, fraction)
        minimums.append(dct_distribution_component(demand["billed_mw"], voltage))
        prior.append(demand["billed_mw"])
    # An established 100 MW demand history before the hypothetical exit notice.
    history = [DCT_CONTRACT_MW] * 11
    exit_parts=[]
    for _ in range(36):
        demand=dct_billing_demand(0,DCT_CONTRACT_MW,history)
        exit_parts.append(dct_distribution_component(demand["billed_mw"],voltage))
        history.append(demand["billed_mw"])
    return {"modeled_term_years":ramp_years+8,"earliest_exit_after_completed_year":ramp_years+5,
            "distribution_customer_minimums_full_term_usd":sum(minimums),
            "partial_collateral_if_credit_exception_not_met_usd":0.5*sum(minimums),
            "partial_36_month_exit_component_usd":sum(exit_parts),
            "scope":"Distribution/customer components only. Riders omitted; not the full legal obligation."}


def run_tariff_analysis(markets, rates):
    """Ohio Power Company (AEP Ohio) only: this tariff is not assigned to MISO Indiana Hub."""
    prices=markets["PJM"]
    if DCT_SERVICE_VOLTAGE not in DCT_2025_RATES:
        raise ValueError("Invalid tariff service voltage.")
    selected, _, _ = peak_hours(markets)
    scenarios=[("normal","Normal operation",1.0,None,False,True),
               ("reduced_80","Sustained 80% load",.8,None,False,True),
               ("reduced_50","Sustained 50% load",.5,None,False,True),
               ("reduced_50_no_peak","50% load; no prior 100 MW peak",.5,None,False,False),
               ("peak_flex","20% cut at 10 system peaks",1.0,None,True,True),
               ("ramp_1","Ramp year 1: actual peak 30 MW",.3,.5,False,False),
               ("ramp_2","Ramp year 2: actual peak 50 MW",.5,.65,False,False),
               ("ramp_3","Ramp year 3: actual peak 60 MW",.6,.8,False,False),
               ("ramp_4","Ramp year 4: actual peak 70 MW",.7,.9,False,False)]
    month_keys=sorted({(r["time_ept"].year,r["time_ept"].month) for r in prices})
    months={key:[r for r in prices if (r["time_ept"].year,r["time_ept"].month)==key] for key in month_keys}
    monthly=[];annual=[]
    for scenario_id,label,scale,ramp,flex,established in scenarios:
        history=[DCT_CONTRACT_MW]*11 if established else []
        these=[]
        for (year,month),subset in months.items():
            supply=dct_supply_cost(subset,rates["PJM"],scale,selected["PJM"] if flex else ())
            demand=dct_billing_demand(supply["actual_peak_mw"],DCT_CONTRACT_MW,history,ramp)
            billed=dct_distribution_component(demand["billed_mw"])
            reference=dct_distribution_component(demand["actual_mw"])
            for offer in OFFERS:
                row={"scenario_id":scenario_id,"scenario":label,"market":"PJM / Ohio Power Company (AEP Ohio) only",
                     "month":f'{year}-{month:02d}',"contract":offer,"service_voltage":DCT_SERVICE_VOLTAGE,
                     "tariff_snapshot":"Original DCT effective 2025-07-23; counterfactual case study",
                     "load_scale":scale,"prior_100_mw_peak_assumed":established,
                     "ramp_commitment_mw":DCT_CONTRACT_MW*ramp if ramp else None,
                     "mwh":supply["mwh"],**demand,
                     "supplier_model_usd":supply["supplier_totals"][offer],
                     "distribution_customer_metered_reference_usd":reference,
                     "distribution_customer_with_dct_usd":billed,
                     "floor_increment_usd":billed-reference,
                     "modeled_total_with_dct_usd":supply["supplier_totals"][offer]+billed,
                     "modeled_total_metered_reference_usd":supply["supplier_totals"][offer]+reference}
                monthly.append(row);these.append(row)
            history.append(demand["billed_mw"])
        for offer in OFFERS:
            group=[r for r in these if r["contract"]==offer]
            path_parts=[]
            for r in group:
                if path_parts and math.isclose(path_parts[-1][0],r["billed_mw"],abs_tol=1e-9):
                    path_parts[-1][1]+=1
                else:
                    path_parts.append([r["billed_mw"],1])
            billing_path="; ".join(f"{mw:g} MW x {n} month{'s' if n != 1 else ''}" for mw,n in path_parts)
            annual.append({"scenario_id":scenario_id,"scenario":label,"contract":offer,
                 "prior_100_mw_peak_assumed":established,"billing_path":billing_path,
                 "service_voltage":DCT_SERVICE_VOLTAGE,"mwh":sum(r["mwh"] for r in group),
                 "minimum_monthly_billed_mw":min(r["billed_mw"] for r in group),
                 "maximum_monthly_billed_mw":max(r["billed_mw"] for r in group),
                 "binding_months":sum(r["binding"] for r in group),
                 **{k:sum(r[k] for r in group) for k in ("supplier_model_usd","distribution_customer_metered_reference_usd","distribution_customer_with_dct_usd","floor_increment_usd","modeled_total_with_dct_usd","modeled_total_metered_reference_usd")}})
    for filename,data in [("aep_dct_monthly.csv",monthly),("aep_dct_scenarios.csv",annual)]:
        with (ROOT/filename).open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
    commitments=dct_financial_commitments()
    sources={"verified_on":"2026-10-27","snapshot":"2025 original DCT, not current rates",
             "original_tariff_url":DCT_SOURCE,"sheets":"223-1 through 223-7; PDF pages 116-122 in saved PUCO21 file",
             "summary_url":DCT_SUMMARY_SOURCE,"contracted_load_source":DCT_LOAD_SOURCE,
             "contracted_load_as_of":"2026-02-12","contracted_mw_total":17861,
             "contracted_mw_pre_tariff":12219,"contracted_mw_under_dct":5642,
             "current_rate_warning":"October 2026 tariff contains revised rates and provisions; this is a historical policy case study.",
             "service_voltage_assumed":DCT_SERVICE_VOLTAGE,"historical_rates":DCT_2025_RATES,
             "excluded":"Applicable riders (including BTCR), reactive charges, taxes, site investment/CIAC, losses, and rate changes. Hourly peaks proxy 30-minute demand. No affiliate allocation.",
             "ratchet_example":"Previous 100 MW operating/billing peak; 50 MW thereafter: 85 MW for 11 months, 82.5 MW in month 12, absent a new peak.",
             "ramp_rule":"Original sheet 223-3: 85% of agreed Load Ramp Contract Capacity; sliding formula applies after ramp.",
             "financial_commitments":commitments}
    (ROOT/'aep_dct_assumptions.json').write_text(json.dumps(sources,indent=2))
    svg=dct_floor_chart();(ROOT/'aep_dct_floor.svg').write_text(svg)
    dct_write_report(annual,monthly,commitments,svg)
    print('\nOhio Power Company (AEP Ohio) DATA-CENTER TARIFF: ORIGINAL 2025 RULE CASE STUDY')
    print('  Ohio Power Company (AEP Ohio) only; no DCT applied to MISO. Historical primary-service illustration.')
    print('  100 MW: sliding contract floor 82.5 MW; prior 100 MW peak creates 85 MW ratchet.')
    print('  Floor applies to billing demand, not 85% of energy or the complete customer bill.')
    print('  50% established-load example: 85 MW for months 1-11; 82.5 MW in month 12.')
    print('  Requires a prior 100 MW billing peak; no new peak is assumed.')
    print('  Floor increment: [(85-50)*11 + (82.5-50)]*1000*$6.33 = $2,642,775.')
    print('  Ramp floors use 85% of agreed ramp capacity, not the post-ramp sliding formula.')
    for row in annual:
        if row['contract']=='Index plus adder':
            print(f"  {row['scenario']:<34} annual floor increment ${row['floor_increment_usd']:,.2f}")
    print('  Reports:',ROOT/'aep_dct_report.html',ROOT/'aep_dct_scenarios.csv')
    return annual,monthly


def dct_write_report(annual, monthly, commitments, svg):
    money=lambda v:f'${v:,.0f}'
    sections=[]
    for i,offer in enumerate(OFFERS):
        rows=[]
        for r in annual:
            if r['contract']!=offer:continue
            rows.append('<tr>'+f'<th>{escape(r["scenario"])}</th><td>{r["minimum_monthly_billed_mw"]:.2f}–{r["maximum_monthly_billed_mw"]:.2f}</td><td>{escape(r["billing_path"])}</td><td>{money(r["supplier_model_usd"])}</td><td>{money(r["distribution_customer_with_dct_usd"])}</td><td>{money(r["floor_increment_usd"])}</td><td>{money(r["modeled_total_with_dct_usd"])}</td></tr>')
        sections.append(f'<section class="contract" id="contract-{i}" {"hidden" if i!=1 else ""}><h2>{escape(offer)}: annual scenario comparison</h2><div class="scroll"><table><caption>One illustrative operating year, priced with 2025 PJM hub data. Not a complete utility bill.</caption><thead><tr><th>Scenario</th><th>Billed demand range (MW)</th><th>Monthly billing path</th><th>Supplier model</th><th>DCT distribution/customer</th><th>Floor increment*</th><th>Modeled subtotal</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></div></section>')
    options=''.join(f'<option value="contract-{i}" {"selected" if i==1 else ""}>{escape(o)}</option>' for i,o in enumerate(OFFERS))
    rate=DCT_2025_RATES[DCT_SERVICE_VOLTAGE]
    html=f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Ohio Power Company (AEP Ohio) DCT tariff case study</title>
<style>body{{font:16px/1.55 system-ui,sans-serif;margin:0;background:#f4f6f8;color:#172b3a}}main{{max-width:1300px;margin:auto;padding:32px}}h1{{font-size:30px;line-height:1.2}}h2{{font-size:22px;margin-top:30px}}.note{{padding:15px 20px;border-left:3px solid #0072B2;background:white}}svg{{width:100%;height:auto;background:white}}.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;background:white;font-size:13px}}th,td{{padding:11px;border-bottom:1px solid #dce3e8;text-align:right;white-space:nowrap}}th:first-child{{text-align:left}}tbody th{{font-weight:500}}thead{{background:#e7edf2}}caption{{text-align:left;padding:12px 0;font-weight:600}}li{{margin:8px 0}}select{{font:inherit;padding:8px}}a{{color:#006a9e}}.small{{font-size:13px;color:#526674}}[hidden]{{display:none!important}}</style>
<main><p><a href="model_assumptions.html">Model assumptions: reasons and historical sources</a></p><h1>Ohio Power Company (AEP Ohio) data-center tariff: who bears the unused-capacity risk?</h1>
<p>Historical July 2025 Schedule DCT case study, verified October 27, 2026. New 100 MW single-site customer in Ohio Power Company (AEP Ohio) territory. The Indiana/MISO benchmark is not subject to this Ohio tariff.</p>
<div class="note"><strong>The important distinction:</strong> the tariff establishes minimum <em>billing demand</em> for utility charges. It does not require buying 85% of unused hourly electricity. The full utility minimum also includes applicable riders; this model isolates distribution/customer charges and leaves its existing supplier-cost assumptions separate.</div>
<h2>1. The regulatory terms</h2><ul>
<li><strong>Eligibility:</strong> new qualifying data-center load above 25 MW, with rules for existing-load expansions, affiliate aggregation and separate metering. This model assumes one new facility, no affiliate allocation.</li>
<li><strong>Dates:</strong> PUCO adopted the settlement July 9, 2025; original sheets became effective July 23, 2025. Current 2026 tariff sheets have changed, so these outputs are not current-price quotes.</li>
<li><strong>Ramp:</strong> at most four years. Agreed ramp capacity is at least 50%, 65%, 80%, and 90% of final capacity in years 1–4. Ramp billing demand is at least 85% of that agreed ramp capacity.</li>
<li><strong>Post-ramp:</strong> bill the greater of measured monthly demand, the contract's sliding minimum, and 85% of the highest billed demand in the previous 11 months. At 100 MW the sliding minimum is 82.5 MW. In the established-site example, a prior 100 MW operating/billing peak creates an 85 MW ratchet for the next 11 months. With demand staying below the floor and no new peak, the minimum drops to 82.5 MW in month 12. A 100 MW contract alone does not establish a 100 MW historical billing peak.</li>
<li><strong>Term:</strong> the tariff specifies an initial minimum of ramp years plus eight years; a four-year ramp gives 12 years. Do not describe 12 years as an unconditional maximum.</li>
<li><strong>Exit:</strong> the specified exit option opens after five completed post-ramp years and requires 36 months of minimum charges. With a four-year ramp that is after year nine; other commitments may remain.</li>
<li><strong>Financial assurance:</strong> absent the qualifying rating and liquidity exception, guarantee/collateral is 50% of full-term minimum charges at applicable rates. The credit test requires A−/A3 and cash exceeding ten times the requirement; qualifying parent guarantees, letters of credit, or cash may be used. Security is not an additional annual operating expense.</li></ul>
<h3>Ramp calculation check</h3><p>Original Sheet 223-3 applies 85% of the agreed Load Ramp Contract Capacity during the ramp. The sliding formula is explicitly the post-ramp rule. Applying it to ramp capacities would understate the required ramp minimum.</p>
<div class="scroll"><table><caption>100 MW final contract; agreed ramp capacities set at tariff minimums</caption><thead><tr><th>Ramp year</th><th>Agreed ramp capacity (MW)</th><th>Correct ramp minimum (MW)</th><th>Sliding result (not applicable during ramp)</th></tr></thead><tbody>
<tr><th>1</th><td>50</td><td>42.50</td><td>36.25</td></tr><tr><th>2</th><td>65</td><td>55.25</td><td>49.00</td></tr><tr><th>3</th><td>80</td><td>68.00</td><td>62.50</td></tr><tr><th>4</th><td>90</td><td>76.50</td><td>72.50</td></tr></tbody></table></div><p class="small">These ramp examples have not previously operated at 100 MW; no prior 100 MW billing history is assumed. Greater actual monthly demand is still billed when it exceeds the ramp minimum.</p>
<h2>2. Contracted load: commitments, not live demand</h2><p>AEP's February 13, 2026 update reports 17,861 MW contracted as of February 12: 12,219 MW predating DCT plus 5,642 MW under DCT. These projects were scheduled progressively through 2035; the number is neither operating demand nor all DCT-covered load.</p>
<h2>3. What the code calculates</h2><ol>
<li>Read each month's 2025 hourly customer load and supplier costs.</li>
<li>Use the highest modeled hourly load as a proxy for the tariff's actual 30-minute demand measurement.</li>
<li>Calculate ramp or post-ramp minimum and roll forward the last 11 billed monthly demands.</li>
<li>Compute the distribution/customer component: billed MW × 1,000 × rate + customer charge.</li>
<li>Add that component once to the existing supplier model. No floor is applied to MWh or the assumed PJM auction-capacity allocation.</li></ol>
<p><strong>Chosen historical example:</strong> {DCT_SERVICE_VOLTAGE} service at ${rate['distribution_usd_per_kw_month']:.2f}/kW-month plus ${rate['customer_usd_per_month']:,.2f}/month. This voltage is illustrative, not a validated 100 MW connection design. Original transmission-voltage service has no base distribution demand rate; its applicable BTCR and other riders must be modeled to price that service.</p>
{svg}
<h2>4. Operating scenarios</h2><p><label for="contract">Supplier contract: </label><select id="contract">{options}</select></p>{''.join(sections)}
<div class="note"><strong>Exactly what the $2.64 million example uses:</strong> a post-ramp site previously operating at 100 MW then stays at a 50 MW monthly peak. It is billed at 85 MW for 11 months and 82.5 MW for month 12, assuming no new peak. At the historical $6.33/kW-month distribution rate, the increment is <strong>[(85 − 50) × 11 + (82.5 − 50)] × 1,000 × $6.33 = $2,642,775</strong>. The unchanged customer charge cancels in this difference. This is not 85 MW for all 12 months.</div>
<p>Without a prior 100 MW peak, the post-ramp 50 MW case bills at 82.5 MW for all 12 months, giving <strong>$2,468,700</strong> of distribution-floor increment. The ramp scenarios follow their separate 85%-of-ramp rule.</p>
<p class="small">*Floor increment compares the same scenario with a pure actual-demand distribution reference, not with a verified alternative legal tariff. Established cases assume the facility previously operated at 100 MW, with eleven prior billed months at that level; the no-prior-peak case does not. Ratchets roll forward and are not permanent. Ramp rows are separate one-year illustrations at the stated contract stage, not four consecutive calendar years. The model reuses 2025 energy prices for comparison and does not impose DCT retroactively on pre-effective 2025 bills.</p>
<h2>5. Why short curtailment may not reduce the DCT charge</h2><p>Ten curtailed system-peak hours leave other 100 MW hours in each month. The customer's monthly maximum therefore remains 100 MW. Even a sustained reduction can leave billing demand above measured demand because the contract minimum and prior-demand ratchet remain. Energy savings still occur. Do not equate the DCT demand floor with the separate, hypothetical capacity-allocation benefit in the sensitivity report.</p>
<h2>6. Exit and collateral: keep them off the annual bill</h2><p>At frozen historical {DCT_SERVICE_VOLTAGE} distribution/customer rates, a four-year minimum ramp plus eight post-ramp years produces a modeled partial minimum-charge stream of {money(commitments['distribution_customer_minimums_full_term_usd'])}. Half is {money(commitments['partial_collateral_if_credit_exception_not_met_usd'])}. The modeled distribution/customer component of a 36-month exit obligation is {money(commitments['partial_36_month_exit_component_usd'])}.</p>
<div class="note">These are <strong>partial-component illustrations</strong>, not the required full collateral or quoted exit fee: applicable riders, contractual details and other costs are excluded. Credit exceptions are not assessed for a real customer. Collateral is security; its financing/opportunity cost is unmodeled.</div>
<h2>7. Stranded-cost risk</h2><p>If a facility requests 100 MW and later uses much less, the utility may still have built long-lived lines and substations for that commitment. Minimum demand charges keep part of the facility's grid-cost contribution in place; long terms, exit payments and collateral strengthen recovery if it scales back or leaves. That moves more underutilization and default risk to the subscribing customer instead of spreading it to other ratepayers. It mitigates risk; it does not prove every infrastructure cost is recovered.</p>
<h2>Scope and sources</h2><p>Excluded: BTCR and all other applicable riders, reactive demand, taxes, site investment/CIAC, actual losses, future rate changes, discounting, affiliate allocation, and real 30-minute metering. The supplier model retains its explicitly assumed capacity/transmission charges. Do not add unmodeled BTCR on top without first replacing any overlapping supplier transmission assumption.</p>
<p><a href="{DCT_SOURCE}">Original 2025 sheets, PUCO tariff book</a> · <a href="{DCT_SUMMARY_SOURCE}">AEP DCT process and summary</a> · <a href="{DCT_LOAD_SOURCE}">AEP February 2026 contracted-load update</a> · <a href="https://content.govdelivery.com/accounts/OHPUC/bulletins/3e8bb79">PUCO July 9, 2025 order announcement</a></p>
<p class="small">Saved source copies: data/raw/aep_tariff/. Calculations: aep_dct_scenarios.csv and aep_dct_monthly.csv. Assumptions: aep_dct_assumptions.json.</p></main>
<script>const select=document.getElementById('contract');function show(){{document.querySelectorAll('.contract').forEach(e=>e.hidden=e.id!==select.value)}}select.addEventListener('change',show);show();</script></html>"""
    (ROOT/'aep_dct_report.html').write_text(html,encoding='utf-8')



def build_client_recommendation(markets, rates, sensitivity_results, tariff_annual):
    """Client-facing conclusions from computed results, with procurement limits explicit."""
    metrics={market:energy_metrics(prices) for market,prices in markets.items()}
    differences=metrics["PJM"]["energy_cost"]-metrics["MISO"]["energy_cost"]
    cheaper="MISO Indiana Hub" if differences > 0 else "PJM AEP-Dayton Hub"
    if math.isclose(differences,0,rel_tol=0,abs_tol=.01):
        regional="The selected hubs have equal modeled annual energy costs."
    else:
        regional=f"{cheaper} was ${abs(differences):,.0f} lower on energy alone in the modeled period."
    block_share=BLOCK_MW*len(markets["PJM"])/metrics["PJM"]["mwh"]
    lookup={(r["market"],r["contract"],r["scenario_id"]):r for r in sensitivity_results}
    gas_index=abs(lookup[("PJM","Index plus adder","gas_high")]["change_from_baseline_usd"])
    gas_block=abs(lookup[("PJM","Block plus index","gas_high")]["change_from_baseline_usd"])
    capacity=abs(lookup[("PJM","Index plus adder","capacity_high")]["change_from_baseline_usd"])
    flex={market:abs(lookup[(market,"Index plus adder","flex_energy")]["change_from_baseline_usd"]) for market in markets}
    low_load=next(r for r in tariff_annual if r["scenario_id"]=="reduced_50" and r["contract"]=="Index plus adder")
    text=f"""FINAL RECOMMENDATION TO A DATA-CENTER DEVELOPER
Model period: {START_DATE} to {END_DATE}. Hypothetical {max(LOAD_BY_HOUR_MW):g} MW peak facility.

RECOMMENDATION
Proceed to phased site and supplier due diligence, rather than a construction commitment based on this model alone. Obtain quotes for a {BLOCK_MW:g} MW block-plus-index structure and a fixed-price alternative before choosing a supply contract.

1. LOCATION AND DELIVERY
{regional} This does not establish which state or site has the lowest total cost. Compare confirmed energization dates, connection costs, site-specific prices, utility tariffs and reliability requirements before selecting a location.

2. CONTRACT STRUCTURE
The {BLOCK_MW:g} MW block covers {block_share:.1%} of modeled annual electricity use. In the assumed +30% gas stress, the PJM annual cost increase falls from ${gas_index:,.0f} under index-plus-adder to ${gas_block:,.0f} under block-plus-index. That supports seeking block quotes for partial price protection, not claiming guaranteed savings. Request a fixed-price alternative if budget certainty is the priority. All three observed annual totals tie because the rates use same-period historical averages; actual offers may differ.

3. CAPACITY AND UNDERUTILIZATION
The assumed +50% capacity-price stress adds ${capacity:,.0f} per year even with fixed energy pricing. For a qualifying new site in Ohio Power Company (AEP Ohio) territory, price the signed ramp and minimum-demand obligations before reserving capacity. In the historical {DCT_SERVICE_VOLTAGE}-service example, sustained 50% load adds ${low_load['floor_increment_usd']:,.0f} to the distribution/customer component versus an actual-demand reference. Its billing path is {low_load['billing_path']}, assuming a previous 100 MW peak and no new peak. The ramp uses its separate 85%-of-agreed-ramp rule. These 2025 tariff rates are not current quotes or complete utility bills, and this Ohio tariff is not assigned to MISO.

4. FLEXIBILITY
Assess whether a {FLEX_REDUCTION:.0%} reduction in {PEAK_HOURS} high-system-demand hours is operationally feasible without violating service commitments. Gross modeled energy-related savings under index-plus-adder are ${flex['PJM']:,.0f} for PJM and ${flex['MISO']:,.0f} for MISO, before curtailment or implementation costs. Peak hours were selected retrospectively; actual savings depend on prediction and execution. Do not assume this removes the monthly utility-demand floor or guarantees capacity-charge savings.

5. BEFORE APPROVING CONSTRUCTION
Confirm service voltage, utility-approved ramp and contract term, complete demand riders and taxes, exit terms, collateral and liquidity requirements, and binding infrastructure cost responsibilities. Obtain dated supplier quotes and evaluate low-utilization cash flow. Keep collateral funding separate from annual operating expense. The model does not yet include enough site-specific inputs to approve a build or promise a cheapest contract.
"""
    return text


def model_assumption_register(markets, rates):
    """Explain the provenance or rationale of every substantive numerical input."""
    rows=[]
    def add(parameter,value,category,reason,source="",limitation=""):
        rows.append({"parameter":parameter,"current_value":str(value),"classification":category,
                     "basis_or_reason":reason,"source_or_evidence":source,
                     "limitation_or_replacement":limitation})
    pjm=energy_metrics(markets["PJM"])
    block_share=BLOCK_MW*len(markets["PJM"])/pjm["mwh"]
    heat_source="https://www.eia.gov/electricity/annual/html/epa_08_02.html"
    add("START_DATE, END_DATE",f"{START_DATE} to {END_DATE}","Historical sample / scope choice",
        "One completed calendar year captures all seasons rather than extrapolating a single week.",
        "data/sources_2025.json; data/raw/", "One year does not establish normal long-run prices or a forecast.")
    add("NODE_ID, NODE_NAME, MISO_NODE_NAME",f"{NODE_ID}: {NODE_NAME}; {MISO_NODE_NAME}","Historical observations",
        "Compare official day-ahead hub benchmarks at matched physical hours with identical demand.",
        PJM_SOURCE_URL+" ; "+MISO_SOURCE_URL,
        "Hubs are not customer-meter prices, and these hubs do not represent entire states or markets.")
    add("PRICE_INPUTS",f"{len(markets['PJM']):,} matched hours per market", "Historical observations",
        "PJM export plus 365 MISO daily reports, with raw content and checksums retained.",
        "data/pjm_prices.csv; data/miso_prices.csv; data/sources_2025.json; data/miso_2025_sources.json",
        "PJM export includes one excluded 2026 endpoint; no missing modeled prices are invented.")
    add("PJM_RETRIEVED_DATE, MISO_RETRIEVED_DATE",f"{PJM_RETRIEVED_DATE}; {MISO_RETRIEVED_DATE}","Provenance",
        "Records when the downloaded historical input files were obtained, not their delivery dates.","data/sources_2025.json")
    add("EASTERN, MISO_EST", "Eastern prevailing time; fixed EST UTC-05:00", "Source time conventions",
        "UTC matching preserves both fall-back hours and the spring-forward gap; the same EPT clock drives both customer loads.",
        "PJM datetime_beginning_utc/ept fields; MISO report header: all hour-ending values in EST",
        "Local clock days can contain 23 or 25 hours; billing uses calendar days.")
    add("LOAD_BY_HOUR_MW",f"85 MW x16 hours + 100 MW x8 hours; {pjm['average_load_mw']:.0f} MW annual average", "Illustrative customer",
        "A simple high-utilization example: (85*16+100*8)/24=90 MW, so average/100 MW peak gives 90% load factor.",
        "Arithmetic from LOAD_BY_HOUR_MW", "Not an observed data-center load trace. Replace with metered or engineering demand.")
    add("BLOCK_MW",f"{BLOCK_MW:g} MW; {block_share:.1%} of annual MWh", "User-retained hedge design",
        f"Partial hedge below the normal {min(LOAD_BY_HOUR_MW):g} MW hourly minimum, leaving {min(LOAD_BY_HOUR_MW)-BLOCK_MW:g} MW of normal minimum-load headroom and some index exposure.",
        "User instruction to retain 70 MW; arithmetic from modeled demand", "Not the cost-optimal block in every scenario. Flexibility can reduce some hours to 68 MW, below this block.")
    add("INDEX_ADDER_USD_PER_MWH",f"${INDEX_ADDER_USD_PER_MWH:g}/MWh", "Illustrative supplier fee",
        "A visible round markup distinguishes wholesale hub prices from supplier service and tests indexed contract economics.",
        "Modeling choice, not a quoted supplier fee", "Includes assumed supplier risk/margin in contract calculations; obtain a dated supplier quote.")
    for market in markets:
        add(f"{market} fixed benchmark",f"${rates[market]['fixed']:.4f}/MWh", "Derived historical benchmark",
            "Same-period load-weighted hub price plus the assumed index adder; fixes the modeled price while volumes vary.",
            f"benchmark_rates(); {market} historical hourly prices", "Uses hindsight. Not a forward price, actual fixed offer, or evidence of procurement savings.")
        add(f"{market} block benchmark",f"${rates[market]['block']:.4f}/MWh", "Derived historical benchmark",
            "Same-period simple hourly mean plus the assumed adder; equal block MWh every physical hour use an unweighted average.",
            f"benchmark_rates(); {market} historical hourly prices", "No separate volume-specific supplier quote or hedge premium. Baseline annual contracts tie by construction.")
    add("CAPACITY_ALLOCATED_MW",f"{CAPACITY_ALLOCATED_MW:g} MW", "Illustrative allocation",
        "Keeps the customer's coincident capacity obligation distinct from its 100 MW nameplate/monthly peak; 75 MW is an assumed 75% allocation.",
        "Modeling choice, not a measured capacity tag", "Replace with utility/EDC-assigned capacity obligation; do not infer it from the load factor or DCT floor.")
    add("CAPACITY_USD_PER_MW_DAY",f"${CAPACITY_USD_PER_MW_DAY:g}/MW-day", "Illustrative cost anchor",
        "A round, nonzero daily rate makes fixed-cost exposure and the +/-50% capacity stress easy to interpret.",
        "Modeling choice, not an auction result", "Must be replaced with delivery-period and location-specific capacity costs for procurement; PJM and MISO prices differ.")
    add("TRANSMISSION_BILLING_MW",f"{TRANSMISSION_BILLING_MW:g} MW", "Illustrative billing basis",
        "Uses the facility's modeled maximum demand as a transparent demand-charge proxy.",
        "Modeling choice based on 100 MW customer peak", "Actual transmission/rider billing may use different demand definitions.")
    add("TRANSMISSION_USD_PER_MW_DAY",f"${TRANSMISSION_USD_PER_MW_DAY:g}/MW-day", "Illustrative cost anchor",
        "A separate daily network-charge placeholder prevents treating hub energy as the entire bill.",
        "Modeling choice, not a transmission tariff", "Replace with applicable utility/rider charges; remove any overlapping placeholder before adding real BTCR.")
    add("ANCILLARY_USD_PER_MWH",f"${ANCILLARY_USD_PER_MWH:g}/MWh", "Illustrative cost anchor",
        "A small explicit usage-linked placeholder shows services beyond energy while preserving understandable arithmetic.",
        "Modeling choice, not a measured average", "Actual ancillary settlements vary by market, hour, product and supply contract.")
    add("RISK_PREMIUM_USD_PER_MWH",f"${RISK_PREMIUM_USD_PER_MWH:g}/MWh", "Illustrative cost-stack input",
        "Separately displays a risk allowance in the teaching cost stack.", "Modeling choice, not a calibrated risk premium",
        "Not added to contract totals: those already use the adder. Derive actual premiums from residual risk/quotes.")
    add("SUPPLIER_MARGIN_PERCENT",f"{SUPPLIER_MARGIN_PERCENT:g}%", "Illustrative cost-stack input",
        "A transparent markup on the cost-stack subtotal demonstrates cost-plus pricing.", "Modeling choice, not a supplier profitability benchmark",
        "Applies only to the illustrative cost stack; not added again to fixed/index/block offers.")
    add("UNIFORM_NON_ENERGY_RATES", "Identical placeholder rates in PJM and MISO", "Controlled-comparison simplification",
        "Holds other assumptions constant so the hub-price effect is visible.", "Experimental design",
        "Does not establish comparable real customer bills; replace with site-specific tariffs.")
    add("TRIALS",f"{TRIALS:,}", "Simulation design",
        "A round sample size provides many synthetic outcomes for an educational distribution chart.", "Modeling choice",
        "No convergence proof or calibrated probability forecast is claimed.")
    add("SEED",SEED, "Reproducibility choice", "A fixed seed makes repeated runs comparable; 2025 matches the data year.", "Modeling choice", "Seed is not an economic input or historical estimate.")
    add("BLOCK_DAYS",f"{BLOCK_DAYS} days", "Bootstrap design",
        "One-week blocks retain nearby daily price/load patterns better than independently drawing every day.", "Modeling choice",
        "Circular year wrapping and unrestricted seasonal resampling do not preserve the full annual seasonal path; sampled DST days can change synthetic physical-hour totals.")
    add("PRICE_SIGMA",f"{PRICE_SIGMA:.0%}", "Uncalibrated stress parameter",
        "Adds an illustrative annual price-level disturbance on top of historical block resampling.", "Modeling choice, not measured historical volatility",
        "Not the gas shock. Applied as a mean-one lognormal price multiplier; requires calibration for forecasting.")
    add("LOAD_SIGMA, LOAD_CLIP",f"{LOAD_SIGMA:.0%}; multiplier clipped to {LOAD_CLIP}", "Uncalibrated stress parameters",
        "Tests moderate annual demand uncertainty; clipping prevents extreme example loads and keeps simulated minimum demand above the 70 MW block.", "Modeling choice",
        "Not measured forecast error. Clipping is a modeling guardrail, not a contractual usage limit.")
    add("SIMULATION_DEPENDENCE", "Same resampled days and same annual shocks in both markets", "Simulation design",
        "Paired draws compare the two hubs under a common hypothetical environment.", "run_monte_carlo()",
        "Common shocks imply strong dependence; price/load shocks are drawn independently of one another. These correlations are not estimated.")
    add("SIMULATION_QUANTILES", "P5 / P50 / P95", "Reporting convention",
        "Shows lower, median and high simulated outcomes instead of only an average.", "Modeling choice",
        "Conditional simulation percentiles, not validated real-world confidence bounds; DCT is analyzed separately.")
    add("BASE_GAS_USD_PER_MMBTU",f"${BASE_GAS_USD_PER_MMBTU:.2f}/MMBtu", "Historical reference",
        "EIA reports the 2025 annual Henry Hub spot average as $3.52/MMBtu.",GAS_SOURCE,
        "National gas benchmark, not delivered fuel at a particular PJM/MISO marginal generator.")
    add("HEAT_RATE_MMBTU_PER_MWH",f"{HEAT_RATE_MMBTU_PER_MWH:g} MMBtu/MWh", "Historically informed approximation",
        "Rounded efficient combined-cycle reference: EIA Table 8.2 reports 7,535 Btu/kWh in 2025, equivalent to 7.535 MMBtu/MWh (2024: 7.548).",heat_source,
        "Tested fleet full-load heat rate is not an observed hourly marginal heat rate or dispatch model.")
    add("GAS_RESPONSE_FACTOR",GAS_RESPONSE_FACTOR, "Uncalibrated response assumption",
        "Attenuates the full gas-fuel-cost translation to avoid treating every LMP dollar/hour as fully gas-driven.", "Modeling choice, not a measured 60% coefficient",
        "Not the gas generation share or fraction of gas-marginal hours. A fitted gas/power relationship is needed for empirical forecasts.")
    shifts=sorted({r[2] for r in SCENARIOS})
    add("GAS_STRESS",shifts, "User-requested stress range",
        "Tests +/-30% around the gas reference while holding fixed/block hedge prices locked.", "User scenario specification",
        "Power shift = gas reference * gas percentage * heat rate * response factor; shocks are not probabilities.")
    add("CAPACITY_STRESS",sorted({r[3] for r in SCENARIOS}), "User-requested stress range",
        "Tests +/-50% of the placeholder daily capacity price with the capacity allocation unchanged unless explicitly labeled.", "User scenario specification",
        "Not an estimate of future capacity auction changes.")
    add("FLEX_REDUCTION, PEAK_HOURS",f"{FLEX_REDUCTION:.0%} reduction in {PEAK_HOURS} hours", "Operational stress assumption",
        "Tests a limited, visible amount of peak flexibility rather than assuming year-round demand can be switched off.",
        "Roadmap scenario design; data/system_load_2025.csv for event selection", "Operational feasibility is unverified; no workload loss, rebound, backup-fuel cost or implementation cost is included.")
    quality=Counter()
    with (DATA_DIR/'system_load_2025.csv').open(newline='',encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):quality[row['demand_source']]+=1
    add("PEAK_SELECTION_AND_DATA_QUALITY",dict(quality), "Historical inputs / hindsight selection",
        "Selects each market's ten highest available EIA-930 system-demand hours, not its highest-price hours.",
        "data/system_load_2025_sources.json; energy_sensitivity_peak_hours.csv", "EIA-filled and missing observations are disclosed. Hindsight-selected hours are not a validated peak forecast or tariff-specific billing peaks.")
    add("FLEX_CAPACITY_BENEFIT", "20% lower allocation, 75 to 60 MW, only in the labeled optional case", "Hypothetical benefit",
        "Separates a possible capacity-allocation benefit from direct energy savings.", "Modeling assumption, not an entitlement",
        "Annualized prospective illustration, not retroactive savings; utility rules and successful coincident-peak response must be verified.")
    add("BLOCK_SURPLUS_SETTLEMENT", "Surplus sold at LMP; no adder credit", "Contract assumption",
        "Explicitly accounts for overhedging when a flexible hour falls below the fixed block.", "scenario_cost(); dct_supply_cost()", "Requires actual resale/netting rights; no transaction fee is modeled.")
    add("DCT_CONTRACT_MW",f"{DCT_CONTRACT_MW:g} MW", "Illustrative customer commitment",
        "Matches the modeled 100 MW peak and tests the requested new-facility tariff case.", "Customer scenario design",
        "Assumes one qualifying new site and no affiliate allocation; final contracted demand must come from the utility agreement.")
    add("DCT_SERVICE_VOLTAGE",DCT_SERVICE_VOLTAGE, "Illustrative service configuration",
        "Primary service exposes the published base distribution demand charge for a clear minimum-bill example.", "Modeling choice, not a confirmed connection design",
        "100 MW does not establish service voltage. Transmission service uses different rates/riders and cannot be priced using primary demand charges.")
    add("DCT_2025_RATES",DCT_2025_RATES, "Historical tariff rates",
        "Original sheet 223-3 effective July 23, 2025; rate table was visually verified in the saved source.",DCT_SOURCE,
        "Historical rule case study, not current 2026 rates. Reactive charges and applicable riders are excluded.")
    add("DCT_RAMP_FRACTIONS",DCT_RAMP_FRACTIONS, "Historical tariff rule",
        "Original sheet 223-1 specifies minimum agreed ramp commitments; sheet 223-3 applies 85% to that ramp capacity.",DCT_SOURCE,
        "Agreed commitments may be higher. The sliding post-ramp formula is not used during ramp.")
    add("DCT_FLOOR_AND_RATCHET", "Sliding post-ramp floor; 85% of highest prior 11 billed months", "Historical tariff rules",
        "Original sheets 223-3/223-4: a 100 MW contract has an 82.5 MW tier floor; prior 100 MW billed demand produces an 85 MW ratchet.",DCT_SOURCE,
        "85 MW lasts eleven months after the last 100 MW peak in the low-load case; then 82.5 MW absent a new peak. Not an 85% wholesale energy purchase requirement.")
    add("DCT_SCENARIO_LOADS_AND_HISTORY", "100%, 80%, 50%; ramp-stage actual peaks 30/50/60/70 MW", "Illustrative utilization stresses",
        "Normal, low-usage and below-commitment ramp cases make the demand floor visible. Established cases assume earlier 100 MW operation; a separate no-prior-peak case is included.", "Scenario design",
        "Not an observed occupancy forecast. Ramp rows are separate one-year stage illustrations using 2025 prices, not a multiyear price forecast.")
    add("DCT_DEMAND_METER_PROXY", "Maximum hourly load stands in for 30-minute demand", "Data-resolution approximation",
        "The project has hourly load/price inputs; a flat load inside each modeled hour is assumed.", "Model data resolution; original tariff specifies 30-minute demand",
        "Actual interval metering is needed for real billing; short peaks can change the charge.")
    add("DCT_TERM_EXIT_COLLATERAL", "Ramp +8 years; exit option after 5 post-ramp years; 36 months minimum charges; 50% full-term collateral subject to exception", "Historical tariff terms",
        "Uses original contractual protections to explain underutilization, exit and credit risk.",DCT_SOURCE,
        "Dollar illustrations include only distribution/customer components at frozen rates. Full rider-inclusive obligations, financing cost, discounting and customer credit eligibility are not calculated.")
    add("DCT_RULE_SCOPE", "Ohio Power Company (AEP Ohio) only; historical counterfactual", "Scope restriction",
        "The Ohio tariff is not assigned to MISO Indiana. Historical price shapes illustrate a prospective new customer, not retroactive billing before tariff effectiveness.",DCT_SUMMARY_SOURCE,
        "Existing load, affiliates and a signed ESA can change applicability; current tariff must be checked for a real project.")
    add("DCT_CONTRACTED_LOAD_CONTEXT", "17,861 MW = 12,219 pre-tariff + 5,642 DCT; as of 2026-02-12", "Historical company disclosure",
        "Explains the scale of binding commitments and why minimum-charge protections matter.",DCT_LOAD_SOURCE,
        "Contracted projects, not live demand; not all 17,861 MW is subject to the new tariff.")
    add("EXCLUSIONS_AND_PRICE_TAKING", "No taxes, real site riders, losses, CIAC, endogenous market feedback or financing costs", "Scope simplification",
        "Keeps this teaching model focused on hub energy, contract structures and selected tariff mechanisms.", "Model scope",
        "Do not interpret subtotal comparisons as complete site budgets or construction approval.")
    return rows


def write_assumption_register(markets, rates):
    rows=model_assumption_register(markets,rates)
    csv_path=Path(__file__).with_name('model_assumptions.csv')
    html_path=Path(__file__).with_name('model_assumptions.html')
    with csv_path.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    parts=[]
    for row in rows:
        source=row['source_or_evidence']
        # Turn only explicit source URLs into links; retain local evidence names as text.
        links=[]
        for item in source.split(' ; '):
            links.append(f'<a href="{escape(item,quote=True)}">{escape(item)}</a>' if item.startswith('https://') else escape(item))
        parts.append('<tr>'+''.join(f'<td>{escape(row[k])}</td>' for k in ['parameter','current_value','classification','basis_or_reason'])+'<td>'+'<br>'.join(links)+'</td><td>'+escape(row['limitation_or_replacement'])+'</td></tr>')
    html='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Model assumptions and evidence</title><style>body{font:15px/1.5 system-ui,sans-serif;color:#172b3a;background:#f4f6f8;margin:0}main{max-width:1550px;margin:auto;padding:30px}h1{font-size:28px}.note{background:white;border-left:3px solid #0072B2;padding:14px 18px}.scroll{overflow:auto}table{border-collapse:collapse;background:white;width:100%;margin-top:24px;font-size:13px}th,td{padding:12px;border-bottom:1px solid #dce3e8;text-align:left;vertical-align:top;min-width:140px}td:nth-child(4),td:nth-child(6){min-width:270px}th{background:#e7edf2}a{color:#006a9e;overflow-wrap:anywhere}input{padding:10px;width:min(600px,90%);font:inherit;margin-top:20px}</style><main><h1>Why each model assumption is here</h1><p>2025 PJM/MISO model. Evidence reviewed October 27, 2026. All numerical settings are unchanged, including the 70 MW block.</p><div class="note"><strong>Evidence is not the same as an assumption.</strong> Historical prices and tariff terms have sources. Derived rates have formulas. Illustrative fees, allocations, response factors and simulation settings have explicit reasons, but are not described as verified market values.</div><p>The 70 MW block is a deliberate partial hedge: 77.8% of annual use, with a 15 MW cushion below the normal 85 MW minimum. It is not asserted to be optimal.</p><label for="filter">Find an assumption: </label><input id="filter" type="search" placeholder="Try capacity, 70 MW, gas, margin, or ramp"><div class="scroll"><table><thead><tr><th>Parameter</th><th>Current value</th><th>Evidence type</th><th>Reason / historical basis</th><th>Source / evidence</th><th>Limit or replacement needed</th></tr></thead><tbody>'''+''.join(parts)+'''</tbody></table></div><p>These entries describe the model, not a supplier quote or engineering design. <a href="energy_sensitivity_report.html">Sensitivity report</a> · <a href="aep_dct_report.html">Tariff case study</a></p></main><script>document.getElementById('filter').addEventListener('input',function(){const term=this.value.toLowerCase();document.querySelectorAll('tbody tr').forEach(row=>row.hidden=!row.textContent.toLowerCase().includes(term));});</script></html>'''
    html_path.write_text(html,encoding='utf-8')
    return csv_path,html_path


def main():
    check_assumptions()
    pjm_prices = read_pjm_prices()
    markets = {"PJM": pjm_prices, "MISO": read_miso_prices(pjm_prices)}
    rates = {market: benchmark_rates(prices) for market, prices in markets.items()}
    period_days = (END_DATE - START_DATE).days + 1
    assumptions_csv, assumptions_html = write_assumption_register(markets, rates)

    def money(amount):
        return f"-${abs(amount):,.2f}" if amount < 0 else f"${amount:,.2f}"

    def table(title, rows):
        print(f"\n{title}")
        print(f"  {'Calculation':<32} {'PJM':>22} {'MISO':>22}")
        print("  " + "-" * 78)
        for label, pjm, miso in rows:
            print(f"  {label:<32} {str(pjm):>22} {str(miso):>22}")

    def contract_table(title, results):
        table(title, [(offer, *(money(results[m]["totals"][offer]) for m in markets)) for offer in OFFERS])

    def lowest(result):
        best = min(result["totals"].values())
        tied = [offer for offer in OFFERS if math.isclose(result["totals"][offer], best, rel_tol=0, abs_tol=0.01)]
        return "All three (tie)" if len(tied) == len(OFFERS) else " / ".join(tied)

    def metric_rows(metrics):
        rows = []
        for label, key, fmt, unit in [
            ("Electricity used", "mwh", ",.0f", " MWh"),
            ("Average load", "average_load_mw", ".2f", " MW"),
            ("Peak load", "peak_load_mw", ".0f", " MW"),
            ("Load factor", "load_factor_percent", ".2f", "%"),
            ("Energy cost", "energy_cost", ",.2f", ""),
            ("Weighted price", "paid_price_usd_per_mwh", ".2f", "/MWh"),
        ]:
            prefix = "$" if key in ("energy_cost", "paid_price_usd_per_mwh") else ""
            rows.append((label, *(f"{prefix}{metrics[m][key]:{fmt}}{unit}" for m in markets)))
        return rows

    print("DATA-CENTER ELECTRICITY COST-TO-SERVE MODEL")
    print(f"Period: {START_DATE} through {END_DATE}; {period_days} calendar days.")
    print(f"Validated {len(pjm_prices):,} consecutive physical hours in each market.")
    print("PJM AEP-DAYTON HUB | MISO INDIANA.HUB; matched by UTC.")
    print("Real historical prices; identical fictional demand and non-energy rates.")
    print("23/25-hour daylight-saving days retained; calendar days used for daily charges.")

    metrics = {m: energy_metrics(prices) for m, prices in markets.items()}
    table("ANNUAL ENERGY BENCHMARKS", metric_rows(metrics))
    print("  Energy = sum(hourly MWh x matched hub price); weighted price = energy cost / MWh.")
    table("RETROSPECTIVE CONTRACT BENCHMARKS", [
        ("Fixed energy benchmark", *(f"${rates[m]['fixed']:.2f}/MWh" for m in markets)),
        ("Block energy benchmark", *(f"${rates[m]['block']:.2f}/MWh" for m in markets)),
        ("Assumed index adder", *(f"${rates[m]['adder']:.2f}/MWh" for m in markets)),
        ("Fixed block each hour", *(f"{BLOCK_MW:.0f} MW" for m in markets)),
    ])
    print("  Fixed = same-period load-weighted price + assumed adder.")
    print("  Block = same-period simple hourly average + assumed adder.")
    print("  These use hindsight, not supplier quotes or forward offers.")
    print("  All three annual totals tie by construction; this is not an investment recommendation.")

    monthly_energy = []
    monthly_contracts = {m: [] for m in markets}
    summary_rows = []
    for year, month in sorted({(row["time_ept"].year, row["time_ept"].month) for row in pjm_prices}):
        label = date(year, month, 1)
        subsets = {m: [row for row in prices if (row["time_ept"].year, row["time_ept"].month) == (year, month)] for m, prices in markets.items()}
        month_metrics = {m: energy_metrics(prices) for m, prices in subsets.items()}
        results = {m: compare_contracts(prices, rates[m]) for m, prices in subsets.items()}
        monthly_energy.append((label, month_metrics["PJM"], month_metrics["MISO"]))
        table(f"MONTHLY ENERGY: {label:%B %Y}", [
            ("Hours", *(len(subsets[m]) for m in markets)),
            ("Electricity used", *(f"{month_metrics[m]['mwh']:,.0f} MWh" for m in markets)),
            ("Energy cost", *(money(month_metrics[m]["energy_cost"]) for m in markets)),
            ("Weighted price", *(f"${month_metrics[m]['paid_price_usd_per_mwh']:.2f}/MWh" for m in markets)),
        ])
        contract_table(f"MONTHLY CONTRACT TOTALS: {label:%B %Y}", results)
        table("LOWEST MONTHLY SAMPLE COST", [("Lowest offer", *(lowest(results[m]) for m in markets))])
        for m in markets:
            monthly_contracts[m].append((label, results[m]))
            summary_rows.append({"month": label.strftime("%Y-%m"), "market": m, "hours": len(subsets[m]), "mwh": month_metrics[m]["mwh"], "energy_cost": month_metrics[m]["energy_cost"], "weighted_price_usd_per_mwh": month_metrics[m]["paid_price_usd_per_mwh"], "pass_through": results[m]["pass_through"], **results[m]["totals"]})

    annual = {m: compare_contracts(prices, rates[m]) for m, prices in markets.items()}
    for m in markets:
        for offer in OFFERS:
            if not math.isclose(sum(r["totals"][offer] for _, r in monthly_contracts[m]), annual[m]["totals"][offer], rel_tol=0, abs_tol=0.01):
                raise ValueError("Monthly and annual contract totals disagree.")
        if not math.isclose(sum(row[1 if m == "PJM" else 2]["energy_cost"] for row in monthly_energy), metrics[m]["energy_cost"], rel_tol=0, abs_tol=0.01):
            raise ValueError("Monthly and annual energy totals disagree.")
    stacks = {m: cost_stack(metrics[m], period_days) for m in markets}
    table("ILLUSTRATIVE ANNUAL COST STACKS", [
        (name, *(money(stacks[m][name]) for m in markets)) for name in stacks["PJM"]
    ] + [("Modeled total", *(money(sum(stacks[m].values())) for m in markets))])
    table("ANNUAL COST STACK PER MWH", [
        (name, *(f"${stacks[m][name] / metrics[m]['mwh']:.2f}/MWh" for m in markets)) for name in stacks["PJM"]
    ] + [("Modeled total", *(f"${sum(stacks[m].values()) / metrics[m]['mwh']:.2f}/MWh" for m in markets))])
    print("  Capacity, transmission, ancillary, risk and margin remain assumptions, not verified tariffs.")
    print("  Contract totals include an adder instead of separate cost-stack risk/margin.")
    for label, factor in (("30% LOWER", 0.7), ("OBSERVED", 1.0), ("30% HIGHER", 1.3)):
        contract_table(f"ANNUAL ELECTRICITY-PRICE SCENARIO: {label}", {m: compare_contracts(prices, rates[m], factor) for m, prices in markets.items()})
    contract_table("FINAL ANNUAL CONTRACT COMPARISON", annual)
    table("ANNUAL LOWEST OFFERS (TIES RETAINED)", [("Lowest offer", *(lowest(annual[m]) for m in markets))])
    print("  Annual MISO - PJM energy difference:", money(metrics["MISO"]["energy_cost"] - metrics["PJM"]["energy_cost"]))
    run_monte_carlo(markets, rates)
    sensitivity_results = run_sensitivities(markets, rates)
    tariff_annual, _ = run_tariff_analysis(markets, rates)
    summary = Path(__file__).with_name("energy_cost_to_serve_monthly.csv")
    with summary.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary_rows[0]))
        writer.writeheader()
        writer.writerows(summary_rows)
    chart = draw_daily_chart(monthly_contracts, monthly_energy, monthly=True)
    print(f"\nMonthly summary: {summary}")
    print(f"Chart saved to: {chart}")
    print(f"PJM source: {PJM_SOURCE_URL} (retrieved {PJM_RETRIEVED_DATE})")
    print(f"MISO source: {MISO_SOURCE_URL} (retrieved {MISO_RETRIEVED_DATE})")
    print("Original downloads and source manifest: data/raw and data/sources_2025.json.")
    print("These are selected hub benchmarks, not customer bills or regional tariff comparisons.")
    print(f"Assumptions, reasons and sources: {assumptions_html}")
    print(f"Assumption register CSV: {assumptions_csv}")
    recommendation = build_client_recommendation(markets, rates, sensitivity_results, tariff_annual)
    recommendation_path = Path(__file__).with_name("data_center_recommendation.txt")
    recommendation_path.write_text(recommendation, encoding="utf-8")
    print(f"Client recommendation saved to: {recommendation_path}")
    print("\n" + recommendation)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ZeroDivisionError) as error:
        raise SystemExit(f"Could not complete the analysis: {error}")
