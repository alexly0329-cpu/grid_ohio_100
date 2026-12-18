"""Refresh website snapshots after running the original Python model."""
import csv
import json
from pathlib import Path
import shutil
import sys
source = Path(sys.argv[1])
target = Path(__file__).resolve().parent / 'data'
names = ['energy_sensitivity_scenarios.csv', 'energy_cost_to_serve_monthly.csv', 'model_assumptions.csv', 'aep_dct_scenarios.csv', 'aep_dct_monthly.csv', 'energy_sensitivity_assumptions.json', 'aep_dct_assumptions.json', 'data_center_recommendation.txt', 'monte_carlo_chart.svg']
# Verify all inputs before changing the existing snapshot.
for name in names:
    if not (source / name).is_file():
        raise FileNotFoundError(source / name)
def rows(name):
    with (source / name).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))
data = {'scenarios': rows(names[0]), 'monthly': rows(names[1]), 'assumptions': rows(names[2])}
for name in names:
    shutil.copy2(source / name, target / name)
(target / 'model.json').write_text(json.dumps(data), encoding='utf-8')
print('Refreshed website snapshots. Run npm test to check compatibility.')
