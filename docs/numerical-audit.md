# Website audit — October 27, 2026

The website agrees with the original Python research for the audited 2025 model. This verifies implementation and consistency; it does not turn modeling assumptions into supplier quotes or forecasts.

## Results

| Check | Result |
|---|---|
| Published sensitivity cases | All 54 rows match the JavaScript calculator within $0.02 |
| Additional slider combinations | 108 combinations independently recomputed from hourly data in Python; all match within $0.02 |
| Tariff paths | 350 combinations of contract demand, actual peak, history and ramp stage; all 12 monthly demands and increments match Python |
| Annual / monthly inputs | 8,760 matched physical hours and 788,400 MWh in each market; 24 monthly rows agree |
| Assumption register | 47 rows, identical to the original research |
| Source handoff | Python, active price/system-load datasets and copied outputs match the original project byte for byte |
| Original verification scripts | Tariff, sensitivity and annual-model checks all pass |

## Key numbers

| Item | Verified value |
|---|---:|
| PJM annual wholesale energy | $36,064,804.76 |
| MISO annual wholesale energy | $34,976,582.20 |
| MISO minus PJM energy cost | −$1,088,222.56 |
| Load-weighted prices | PJM $45.7443/MWh; MISO $44.3640/MWh |
| Annual baseline contract total | PJM $48,336,104.76; MISO $47,247,882.20 |
| 70 MW block annual coverage | 613,200 / 788,400 MWh = 77.7778% |
| Gas +30%, index annual cost change | +$3,746,476.80 in each market |
| Gas +30%, 70 MW block annual cost change | +$832,550.40 in each market |
| Gas +30%, fixed energy annual cost change | $0, holding other factors constant |
| Capacity ±50% annual cost change | ±$2,737,500, with the 75 MW allocation unchanged |
| 100 MW contract / 50 MW actual / prior full-contract peak | 85 MW billed for 11 months, then 82.5 MW; $2,642,775 annual distribution-floor increment |
| Same case without prior full-contract peak | 82.5 MW billed for all 12 months; $2,468,700 increment |
| Minimum ramp commitments | 50 / 65 / 80 / 90 MW for a 100 MW final contract |
| Corresponding 85% ramp floors | 42.5 / 55.25 / 68 / 76.5 MW, before comparison with actual demand |

## Coherence corrections

- Ramp commitments are historical tariff minimums, not arbitrary percentages. An agreement may specify higher commitments.
- The tariff calculator illustrates twelve months at original July 2025 rates. It is not an actual calendar-2025 utility bill.
- The customer charge cancels out of the floor increment, but is included in the annual distribution/customer total.
- Annual market summaries are now derived from the monthly data; exact dollar totals are visible alongside rounded headline values.
- The scenario table identifies its two optional prospective capacity-allocation benefit cases. They are distinct from the energy-only flexible-load switch.
- Fixed, index and block baseline annual totals tie by construction because their rates use the same historical year. This is not proof of an optimal supplier offer.
- Cleveland remains a geographic focal point; no utility service territory is asserted. The Ohio Power Company tariff is not applied to MISO Indiana.

## Sources checked

- [PUCO July 9, 2025 order announcement](https://content.govdelivery.com/accounts/OHPUC/bulletins/3e8bb79): infrastructure cost-shifting rationale.
- [Utility tariff information](https://www.aepohio.com/company/about/rates/data-center-tariff/): order and original effective dates; current process is separate from this historical case.
- Original PUCO tariff book, sheets 223-1 to 223-7; original project’s saved scan and OCR: minimum ramp commitments, primary-service charges, tiered floor and rolling billed-demand ratchet.
- [February 13, 2026 utility release](https://www.aepohio.com/company/news/view?releaseID=10753): 17,861 MW contracted as of February 12, comprising 12,219 MW pre-tariff plus 5,642 MW under DCT; projects scheduled through 2035, not operating load.
- [EIA Henry Hub review](https://www.eia.gov/todayinenergy/detail.php?id=66984): $3.52/MMBtu annual 2025 reference.
- Original PJM/MISO input CSVs, provenance manifests, EIA system-load data and Python source, unchanged in `research/`.

## Reproduce

Run `npm test` and `python3 verify_website.py` from the website folder. The latter recomputes 108 sensitivities from the original hourly data and 350 tariff histories. Original checks are in `research/verify_*.py`.

## Limits

Historical study, not current tariff advice, a forecast, a supplier quote or a site recommendation. Non-energy rates and the gas response factor include explicit assumptions. Flexibility savings exclude implementation, rebound and lost-workload costs. Tariff illustration excludes riders, taxes, connection costs and collateral opportunity costs. Archived raw downloads are not bundled; active inputs and provenance are included. Browser checks cover current desktop and 390-pixel mobile layouts, not every browser or device.
