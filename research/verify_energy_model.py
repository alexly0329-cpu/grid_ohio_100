"""Run: python3 verify_energy_model.py. Uses actual annual CSVs; writes no model outputs."""
import csv
import math
import runpy
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
m = runpy.run_path(str(ROOT / "energy_cost_to_serve.py"))
pj = m["read_pjm_prices"]()
mi = m["read_miso_prices"](pj)
assert len(pj) == len(mi) == 8760
assert all(a["time_utc"] == b["time_utc"] for a, b in zip(pj, mi))
counts = Counter(row["time_ept"].date() for row in pj)
assert len(counts) == 365
assert sorted(counts.values()) == [23] + [24] * 363 + [25]
for day, hours in counts.items():
    if hours != 24:
        subset = [r for r in pj if r["time_ept"].date() == day]
        result = m["compare_contracts"](subset, m["benchmark_rates"](pj))
        expected = m["common_nonenergy_cost"](m["energy_metrics"](subset)["mwh"], 1)
        assert math.isclose(result["pass_through"], expected, abs_tol=1e-8)
assert m["energy_metrics"]([dict(pj[0], price=-10)])["energy_cost"] == -850
for prices in (pj, mi):
    annual = m["energy_metrics"](prices)
    assert annual["mwh"] == 788400
    assert m["cost_stack"](annual, 365)["Assumed capacity"] == 75 * 200 * 365
    rates = m["benchmark_rates"](prices)
    total = m["compare_contracts"](prices, rates)
    months = [[r for r in prices if r["time_ept"].month == month] for month in range(1, 13)]
    for offer in m["OFFERS"]:
        summed = sum(m["compare_contracts"](rows, rates)["totals"][offer] for rows in months)
        assert math.isclose(summed, total["totals"][offer], abs_tol=0.01)
# Missing and duplicate input hours must fail rather than silently alter annual costs.
original = (ROOT / "data/pjm_prices.csv").read_text().splitlines()
globals_ = m["read_pjm_prices"].__globals__
previous = globals_["DATA_DIR"]
try:
    with TemporaryDirectory() as tmp:
        globals_["DATA_DIR"] = Path(tmp)
        for body in (original[:-1], original + [original[1]]):
            (Path(tmp) / "pjm_prices.csv").write_text("\n".join(body) + "\n")
            try:
                m["read_pjm_prices"]()
            except ValueError:
                pass
            else:
                raise AssertionError("Incomplete or duplicate PJM data was accepted")
finally:
    globals_["DATA_DIR"] = previous
print("PASS: full-year coverage, matching, DST charges, negative prices, annual totals, and missing/duplicate rejection.")
