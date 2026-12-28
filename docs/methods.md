# Methods

## Common grid and day

All fields go on a 0.1° grid (6 to 38° N, 68 to 98° E) with one value per **Indian Standard Time day**, because CPCB averages are for IST days. TROPOMI pixels are averaged into each cell. ERA5 (and MERRA-2 AOD, when used) is coarser and is interpolated, so they add no real detail at 0.1°.

## Objective 1: surface AQI

### Target

CPCB's National AQI is the worst of the sub-indices of the measured pollutants. Between breakpoints the sub-index is linear:

| AQI | PM2.5 | PM10 | NO2 | SO2 | O3 (8 h) | CO (8 h, mg/m³) | NH3 |
|---|---|---|---|---|---|---|---|
| 0–50 Good | 0–30 | 0–50 | 0–40 | 0–40 | 0–50 | 0–1 | 0–200 |
| 51–100 Satisfactory | 31–60 | 51–100 | 41–80 | 41–80 | 51–100 | 1.1–2 | 201–400 |
| 101–200 Moderate | 61–90 | 101–250 | 81–180 | 81–380 | 101–168 | 2.1–10 | 401–800 |
| 201–300 Poor | 91–120 | 251–350 | 181–280 | 381–800 | 169–208 | 10.1–17 | 801–1200 |
| 301–400 Very Poor | 121–250 | 351–430 | 281–400 | 801–1600 | 209–748 | 17.1–34 | 1201–1800 |
| 401–500 Severe | 250+ | 430+ | 400+ | 1600+ | 748+ | 34+ | 1800+ |

**Station quality control.** The OpenAQ archive holds zeros and impossible values, so hourly readings outside these ranges are dropped: PM 3 to 1000 µg/m³, NO2 0.1 to 500, SO2, O3 and NH3 0.1 to 1000, CO 0.1 to 55 mg/m³. The lower limits and gas limits follow [a CPCB AQI overview](https://www.erc.mp.gov.in/Documents/doc/ESC_others/AQI-An_Overview.pdf) (which caps PM at 900); the PM limit of 1000 follows what CPCB was reported to say about its analysers. Stuck or repeated values are not yet detected.

µg/m³ and 24-hour means unless stated ([CPCB 2014, as tabulated here](https://pmc.ncbi.nlm.nih.gov/articles/PMC7397983/table/table-1)). A station-day needs 16 hours of data, and an AQI needs three pollutants including PM2.5 or PM10.

Choices we made:

- "Severe" has no published upper end. We interpolate to conventional closing values and cap at 500. This changes the number within Severe, never the category.
- An 8-hour mean needs 6 valid hours, and the day takes its maximum 8-hour mean.
- CPCB [was reported in November 2026](https://newsable.asianetnews.com/india/cpcb-reviews-outdated-aqi-methodology-amid-rising-pollution-concerns-articleshow-dquuv44) to be reviewing the 2015 method. It also excludes PM readings above 999 µg/m³, so the worst hours can be missing from the ground truth.

### Model

The model predicts the six **pollutants**, and the AQI is computed from them. This keeps results interpretable and lets the AQI be recomputed if CPCB changes its formula.

- **Input:** 7 days × 12 predictors × 9 × 9 cells, ending on the target day.
- **CNN** on each day; it passes on both the neighbourhood average and the centre cell.
- **LSTM** over the days, then a small dense head with six outputs.
- **Missing data:** gaps (mainly cloud) are set to the mean and flagged in extra channels, so no day is discarded.
- **Loss:** Huber on standardised log concentrations, ignoring pollutants a station did not measure.

Log targets with this loss favour typical days and tend to underpredict extremes. The `bias` column shows this, and it matters most for Severe days.

### Validation

| Split | Question it answers |
|---|---|
| Spatial blocks (1°, 5 folds) | How good is the map where there is no station? |
| Temporal hold-out (2025) | How good is it in a later period? |

Random splits are avoided: neighbouring stations and days are so alike that they inflate scores. Early stopping uses a separate fold, never the test fold. The hold-out must not guide any choice.

Each score (RMSE, MAE, bias, R, R²) is reported beside a **random forest** on same-cell, same-day predictors and the **training mean**. If the CNN-LSTM does not beat the forest, we will say so and use the simpler model.

### Limits

- Stations are mostly urban, so rural scores are uncertain whatever the split says.
- Satellites see the column at midday in clear sky, while the AQI is a surface daily mean.
- The monsoon has few valid retrievals; maps then lean on meteorology.

## Objective 2: HCHO hotspots

1. **Clean.** Only columns below −0.001 mol/m² are removed, as the [catalogue advises](https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_S5P_OFFL_L3_HCHO). Small negatives are noise around low values, and dropping them would bias means upwards.
2. **Find burning periods.** For each region, days when the 7-day mean fire count is above its 75th percentile, for 10 days or more. VIIRS supplies the counts; MODIS is kept apart as a check, since both see the same fires. Known static sources and low-confidence detections are dropped.
3. **Composite** HCHO over each period, for cells with at least 5 valid days.
4. **Detect hotspots.** A cell must be in the top 5 % *and* significant in a one-sided Getis-Ord Gi* test, with false discovery rate 5 %. Touching cells form a cluster; clusters under 5 cells are dropped.
5. **Link to fires.** Spearman correlation of daily fire and HCHO anomalies for lags of 0 to 5 days, within burning periods. A 31-day running mean is removed first, because a shared season would otherwise look like a link. Intervals come from a block bootstrap. Days when cloud leaves under 30 % of a region's cells count as missing. The same correlation over all days is reported as a second look, not as the main test; a burning period shorter than 20 days gives no main result.
6. **Trace transport.** 48-hour back-trajectories from each hotspot from 13:30 IST each day, on ERA5 100 m winds, counting the fires they pass within 0.5° on the day they pass.

### Reading the results

- HCHO is not only from fires. Over India, [vegetation emissions explain most of the seasonal cycle](https://acp.copernicus.org/articles/18/4549/2018/), and temperature drives both. Hot, dry burning seasons can therefore raise HCHO without any fire effect. A fire link needs the hotspot, the lag correlation and the upwind fires to agree.
- HCHO lasts only hours in daylight, so plumes seen far from fires come mostly from precursors that form HCHO on the way.
- Trajectories are flat, use one wind level and daily mean winds, and ignore mixing. They show direction, not amounts. HYSPLIT or FLEXPART would be the next step.
- Afternoon overpasses miss evening burning, and thick smoke can hide fires, so fire counts are a lower bound.
- Region boxes are approximate analysis areas and not official boundaries.
