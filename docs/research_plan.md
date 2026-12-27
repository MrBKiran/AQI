# Research plan

## Questions

1. How well can satellite columns, AOD and meteorology predict daily surface pollutants and AQI in Indian places **without** a station?
2. Does a CNN-LSTM do better than a random forest on the same data, and where?
3. Where and when do HCHO hotspots appear in India's burning seasons, and which of them can be tied to fires rather than to vegetation or cities?
4. How far, and from where, does burning influence reach the Indo-Gangetic Plain?

## What earlier work suggests

- [Surl et al. (2018)](https://acp.copernicus.org/articles/18/4549/2018/), with OMI and GEOS-Chem: burning adds a clear HCHO signal mainly over northeast India in March and April; vegetation and temperature dominate elsewhere. TROPOMI's finer pixels let us test this again.
- [Kumar et al. (2020)](https://acp.copernicus.org/articles/20/14183/2020/), ground measurements at Mohali, Punjab, 2013 to 2017: the highest HCHO came with crop residue burning. Their site is a possible reference for our columns.
- [Nirwan et al. (2024)](https://pmc.ncbi.nlm.nih.gov/articles/PMC10782015), with TROPOMI over the Delhi airshed: stubble burning linked to more days of high CO.

These disagree on how much burning matters in Punjab, which makes it a good first case.

## Hypotheses

- **H1.** The model beats the training mean at unseen stations for PM2.5 and PM10 in every season, with the weakest scores in the monsoon.
- **H2.** Post-monsoon HCHO hotspots in the northwest Indo-Gangetic Plain follow daily fire anomalies within 0 to 2 days.
- **H3.** Northeast India in March and April has the strongest fire-HCHO link in the country.

H2 and H3 fail if the 95 % interval of the lag correlation includes zero once all years are pooled.

## Stages

| Stage | Work | Done when |
|---|---|---|
| **0. Set-up** | Package, tests, docs, synthetic demo | Tests pass (this version) |
| **1. Pilot** | October and November 2021, all sources, northwest IGP | Every item under "Still to confirm" in [data_sources.md](data_sources.md) is settled, and one station matches CPCB's portal |
| **2. Full data** | 2019 to 2024, all India | Coverage and quality report by region and season |
| **3. AQI model** | Cross-validation, baselines, ablation of each data source, then **one** hold-out run | Score tables by pollutant, season and region |
| **4. HCHO** | Hotspots by season and year, pooled fire link, transport | Hotspot catalogue with evidence for each; sensitivity to the thresholds |
| **5. Release** | Maps, time series, value-added data where terms allow, archived version with a DOI | Another person can reproduce the main tables |

Stage 1 can begin with only the Earth Engine and FIRMS sign-ups (HCHO part), so MOSDAC approval need not hold it up.

## Reporting

- AQI: RMSE, MAE, bias and R against CPCB for each pollutant and the AQI, by season and region, next to both baselines. Also the share of Poor-or-worse days that are caught, since a low RMSE can hide missed episodes.
- HCHO: number, size and strength of hotspots, share with upwind fires, and how results change for 90 and 97.5 % thresholds and for other Gi* radii.
- Negative results are reported too.

## Risks

| Risk | Response |
|---|---|
| MOSDAC approval is slow | Start with MERRA-2 AOD (`--aod merra2`), later compare the two |
| Earth Engine's free quota runs out | Small monthly requests that resume; Contributor tier; run by season |
| Six years do not fit in memory: about 10 GB for the predictors at 0.1° | Work by season or region first; add lazy loading in stage 2 if needed |
| Stations are urban and clustered | Spatial blocks; report by station density; do not over-claim for rural areas |
| CPCB changes the AQI formula | Pollutants are predicted, so only the last step changes |

## Open choices

- **Meteorology.** ERA5 and MERRA-2 are the default. IMDAA is finer over India (about 12 km) and could be tested in stage 3 if its terms allow.
- **TROPOMI versions.** Processor changes over 2018 to 2024 can cause jumps. Stage 2 should check for them before any trend is stated.
