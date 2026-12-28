# Annual PJM / MISO model

Run `python3 energy_cost_to_serve.py` with Python 3.9+ from any directory. No extra packages are needed. The hourly PJM price file is not included in this repository (see below), so add your own copy first.

## Coverage
2025-01-01 through 2025-12-31 in Eastern prevailing time: 8,760 physical hours, matched by UTC. PJM AEP-DAYTON HUB day-ahead total LMP; MISO INDIANA.HUB day-ahead ExPost LMP. Both use exactly the same assumed customer demand.

## Files
- `data/pjm_prices.csv`: hourly PJM prices, not included because PJM's data licence does not let non-members republish them. To rerun the model or its checks, download day-ahead hourly LMPs for pnode 34497127 (AEP-DAYTON HUB), 2025, from https://dataminer2.pjm.com/feed/da_hrl_lmps and save them under this name.
- `data/miso_prices.csv`: full-year MISO input.
- `data/raw/miso_2025/*.csv.gz`: 365 unmodified official daily reports, losslessly compressed.
- `data/sources_2025.json`, `data/miso_2025_sources.json`: source details and original-content checksums.
- `backup_before_annual_2025/`: original weekly model, prices, and chart.

## Outputs
Each run replaces `energy_cost_to_serve_chart.svg` with monthly energy and PJM/MISO contract panels, and `energy_cost_to_serve_monthly.csv` with 24 market-month rows. Results also print to the terminal. `energy_cost_to_serve_output.txt` is a saved snapshot of the verified annual run; the script does not automatically refresh that text snapshot.

## Assumptions
85 MW for local hours 00-15, 100 MW for hours 16-23, 70 MW fixed block. Spring and fall clock changes retain 23/25 physical hours. Daily capacity/transmission charges use calendar days, not hours divided by 24. All non-energy rates remain fictional and identical across markets.

Fixed and block rates are derived from the same year's prices plus an assumed $5/MWh adder. They use hindsight and are NOT supplier quotes. All three observed annual contract totals tie algebraically. Price scenarios hold these baseline rates constant while scaling floating electricity prices; they are not gas-price scenarios. A valid out-of-sample procurement comparison requires a separate calibration period or dated forward/supplier offers.

## Verification
Run `python3 verify_energy_model.py`. Checks include complete annual coverage, matching, both DST days, daily billing, negative prices, monthly/annual reconciliation, and rejection of missing/duplicate hours.

## Gas / capacity / flexibility sensitivities
Run `python3 sensitivity_analysis.py` for sensitivities only, or run the main model to regenerate them along with the existing analysis. Outputs: `energy_sensitivity_report.html` (contract selector, tornado plots, scenario tables), `energy_sensitivity_tornado.svg`, `energy_sensitivity_scenarios.csv` (54 contract-market-scenario rows), `energy_sensitivity_peak_hours.csv`, and `energy_sensitivity_assumptions.json`.

Gas uses EIA 2025 Henry Hub $3.52/MMBtu with an assumed 7.5 MMBtu/MWh heat rate and 0.60 response factor, giving +/-$4.752/MWh LMP for +/-30% gas. These linkage parameters are not empirically fitted. Capacity varies the existing assumed $200/MW-day by +/-50%. Flex curtails 20% in each market's ten highest available EIA-930 demand hours, with no rebound or implementation cost. The primary flex case changes energy only; an additional case assumes 20% lower capacity allocation (75 to 60 MW) as an annualized prospective scenario. These are not verified tariff billing peaks or promised capacity savings. Of 17,520 demand observations, 47 are filled by EIA and one is missing; no missing hourly load is fabricated. Source downloads are under `data/raw/eia930_2025/`. Run `python3 verify_sensitivities.py` to check the sensitivity calculations.

## Single-script integration
All sensitivity calculations, tornado rendering, HTML scenario tables and CSV exports are now included in `energy_cost_to_serve.py`. Run that script with the adjacent `data` folder. The old `sensitivity_analysis.py` is an optional compatibility runner, not a required dependency. The main script regenerates `energy_sensitivity_tornado.svg`, `energy_sensitivity_report.html`, `energy_sensitivity_scenarios.csv`, `energy_sensitivity_peak_hours.csv`, and `energy_sensitivity_assumptions.json`.

## Historical Ohio Power Company (AEP Ohio) DCT case study
The main script now generates `aep_dct_report.html`, `aep_dct_scenarios.csv`, `aep_dct_monthly.csv`, `aep_dct_floor.svg` and `aep_dct_assumptions.json`. Run `python3 verify_dct_tariff.py` for the tariff checks. All tariff functions are embedded in the main file.

This uses ORIGINAL Schedule DCT sheets effective July 23, 2025, not current 2026 prices. The model assumes one new 100 MW primary-voltage facility at the published original $6.33/kW-month plus $138.50/month. Change `DCT_SERVICE_VOLTAGE` only after confirming the actual connection. Transmission-voltage service has no base distribution demand charge in this snapshot; demand-sensitive riders require separate modeling.

DCT floors BILLING DEMAND, not wholesale energy or 85% of the total customer bill. A 100 MW contract has a sliding 82.5 MW minimum; an established 100 MW billing history creates an 85 MW rolling ratchet. Ramp commitments are 50/65/80/90% and the ramp floor is 85% of that commitment. Base distribution/customer charges are added exactly once; existing supplier capacity/transmission assumptions remain separate. Riders, tax, reactive charges, CIAC, losses, 30-minute metering, affiliate allocation and future rate changes are excluded. This is a prospective policy illustration using 2025 prices, not a retroactive reconstruction of actual 2025 bills.

Collateral and exit amounts are explicitly partial distribution/customer illustrations, excluding riders; they are not annual expenses or quotations of the full legal obligation. Ohio Power Company (AEP Ohio) DCT is NOT applied to MISO Indiana. The report contains the requested step-by-step explanation and stranded-cost risk discussion.

### Ratchet clarification
The established-site 50% load case assumes a prior 100 MW operating/billing peak, then 50 MW actual monthly demand: billed at 85 MW for eleven months, 82.5 MW in month twelve absent a new peak. Its exact incremental distribution cost is [(85-50)*11+(82.5-50)]*1000*6.33 = $2,642,775. A separate no-prior-100-MW-peak case bills 82.5 MW for all twelve months and adds $2,468,700. CSVs now include a chronological billing_path and prior-peak assumption. Original sheet 223-3 uses 85% of agreed ramp capacity DURING ramp, giving 42.5/55.25/68/76.5 MW for a 100 MW final contract; sliding tiers apply POST-ramp.

## Final developer recommendation
Each run prints a final client recommendation and saves `data_center_recommendation.txt`. It derives the observed hub difference, block coverage, gas/capacity sensitivities, flexibility savings and low-utilization tariff impact from the current calculated results. Block-plus-index is a structure to obtain real quotes for, not a claimed cheapest offer; the retrospective baseline ties. Construction approval remains conditional on actual energization, site costs, current tariff, supplier pricing and financial commitments.

## Assumption evidence register
Each main-script run generates `model_assumptions.html` (searchable) and `model_assumptions.csv`. The full register is embedded in `model_assumption_register()` and inputs have nearby basis comments. Historical observations/rules, derived benchmarks and illustrative modeling choices are distinguished. All numeric settings, including `BLOCK_MW = 70.0`, are unchanged. Unsourced fees and simulation parameters have short rationales rather than being presented as actual supplier/utility values.
