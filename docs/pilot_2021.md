# Pilot: HCHO and fires, October and November 2021

First run on real satellite data. It covers one season, so it tests the method and does not settle any [hypothesis](research_plan.md).

## Result

In the northwest Indo-Gangetic Plain (IGP), the burning period found from VIIRS fire counts is 1 to 15 November. The largest HCHO hotspot in India in those days covers about 112,000 km² from Punjab to western Uttar Pradesh. It holds 81 % of the VIIRS detections that fell in India.

| 1 to 15 November against 1 to 15 October | Northwest IGP box | Rest of India |
|---|---|---|
| HCHO before (10¹⁵ molec/cm²) | 10.5 | 9.1 |
| HCHO in the burning period | 15.3 (+45 %) | 9.6 (+6 %) |
| VIIRS fires, before and during | 2,900 and 61,431 | 1,183 and 7,374 |
| Mean 2 m temperature change | −8.3 °C | −5.7 °C |

"Rest of India" leaves out the main hotspot too. Inside the hotspot HCHO rose from 12.6 to 19.7, but that figure is inflated, because the hotspot was chosen for being high in November.

**For a fire influence**

- HCHO rose while temperature fell. Vegetation emissions drop with temperature, so they do not explain the rise.
- Across India, 0.5° cells where fires rose more also had a larger HCHO rise: rank correlation 0.35 (95 % interval 0.23 to 0.44, resampling 2° blocks).
- Over all 61 days, HCHO anomalies in the region follow fire anomalies on the same day (0.66, interval 0.39 to 0.74) and the next day (0.67, 0.39 to 0.75).

**Against reading too much into it**

- The planned lag test, within burning periods only, **could not be run**: it needs 20 days and the period has 15. The all-day version above was added after seeing that, and with 61 days the 31-day running mean removes only part of the seasonal rise.
- The eastern IGP shows a weaker same-day correlation (0.33) with few fires. Shared weather, such as clear days that help both sensors, may therefore produce part of the link.
- Calmer, shallower autumn air, city emissions and Diwali (4 November) fall in the same weeks and are not separated.
- The method always marks the top 5 % of cells, so a hotspot alone is not evidence of burning. From 18 to 30 November, hotspots remain along the plain with few fires.
- The "burning period" found for the eastern IGP (18 to 30 November, 525 fires) is an artefact of ranking fires within two months. Judge burning seasons on full years.

## Sensitivity

| Change | Largest hotspot | Fires inside all hotspots |
|---|---|---|
| Default: top 5 %, Gi* radius 3 cells | 112,000 km² | 82 % |
| Top 10 % | 254,000 km² | 90 % |
| Top 2.5 % | 57,000 km² | 71 % |
| Gi* radius 1 or 5 cells | no change | no change |

The place is stable and the size is not: it follows the chosen quantile. Gi* adds almost nothing beyond the quantile here.

## Data notes

- All TROPOMI, ERA5 and MERRA-2 fields downloaded. HCHO has a valid value in most of India on most days; the far south lacks enough clear days in early November.
- On 17 October cloud left so few cells in the northwest that their mean was a false peak. Regional means now need 30 % of the region's cells (`min_region_coverage`). The limit was set after seeing that day.
- AOD is MERRA-2, standing in for INSAT-3D. It is not used in the HCHO analysis.

## Reproduce

Run scripts 00 to 03 for the two months, then `05_build_dataset.py --aod merra2`, `08_hcho_hotspots.py` and `pilot_hcho.py`, all with `--start 2021-10-01 --end 2021-11-30`.

Contains modified Copernicus Sentinel data and Copernicus Climate Change Service information (2021). Fires: NASA FIRMS.
