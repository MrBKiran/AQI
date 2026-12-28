# Surface AQI and HCHO hotspots over India

An open source research project that uses satellite, reanalysis and ground data to:

1. **Map the surface Air Quality Index (AQI) across India**, including where there is no monitoring station, with a CNN-LSTM model checked against CPCB stations (RMSE, R, MAE).
2. **Find formaldehyde (HCHO) hotspots in biomass burning seasons**, link them to fires, and trace where the air came from.

> **Status: pilot stage.** The code runs end to end on synthetic data. On real data, the HCHO analysis has been run for October and November 2021 only; see [the pilot results and their limits](docs/pilot_2021.md). No AQI model or AQI map from real data exists yet. Any number or figure marked *synthetic* only shows that the code works.

## Quick start

No account is needed for this part.

```bash
git clone https://github.com/MrBKiran/AQI.git && cd AQI
conda env create -f environment.yml && conda activate aqi-india
# or, with Python 3.12 and no conda: pip install -r requirements-lock.txt && pip install -e .
python scripts/run_demo.py     # both analyses on synthetic data, about a minute
pytest                         # tests, also on synthetic data
```

The demo writes tables and maps to `outputs/demo/`.

## Methods in brief

| | Surface AQI | HCHO hotspots |
|---|---|---|
| **Inputs** | INSAT-3D AOD; TROPOMI NO2, SO2, CO, O3; ERA5 meteorology | TROPOMI HCHO; MODIS and VIIRS fires; ERA5 100 m winds |
| **Method** | A CNN reads the area around each cell for each of 7 days, and an LSTM reads the sequence. It predicts six pollutants, which CPCB's formula turns into AQI | Burning periods from fire counts, then cells that are in the top 5 % *and* significant in a Getis-Ord Gi* test, grouped into clusters |
| **Checks** | Spatial-block cross-validation, a later hold-out period, random forest and mean baselines | Correlation of fire and HCHO anomalies by lag with block-bootstrap intervals; 48 h back-trajectories |
| **Outputs** | Daily 0.1° maps of six pollutants and AQI; score tables | Hotspot tables and maps, regional time series, upwind fire counts |

Details, assumptions and limits are in [docs/methods.md](docs/methods.md). The plan and its open questions are in [docs/research_plan.md](docs/research_plan.md).

## Data and sign-ups

No data is stored in this repository. Each user downloads it under their own accounts and accepts each provider's terms themselves. [docs/data_sources.md](docs/data_sources.md) has the licences, citations and steps.

| Sign-up | Gives | Needed for |
|---|---|---|
| [Google Earth Engine](https://earthengine.google.com/noncommercial/) | TROPOMI, ERA5, MERRA-2 | Both objectives |
| [NASA FIRMS map key](https://firms.modaps.eosdis.nasa.gov/api/map_key/) | MODIS and VIIRS fires | HCHO hotspots |
| [OpenAQ](https://explore.openaq.org/register) | CPCB station measurements | Surface AQI |
| [MOSDAC](https://mosdac.gov.in/signup/) | INSAT-3D AOD (account needs approval) | Surface AQI. MERRA-2 AOD can stand in until approval |

Copy `.env.example` to `.env`, fill it in, load it with `set -a; source .env; set +a`, run `earthengine authenticate` once (on a server or cloud session, use a [service account](docs/data_sources.md#earth-engine-login-on-a-server-or-cloud-session) instead), then:

```bash
P="--start 2021-10-01 --end 2021-11-30"          # try a short period first
python scripts/00_download_boundary.py
python scripts/01_download_gee.py $P
python scripts/02_download_fires.py $P
python scripts/03_download_openaq.py $P
python scripts/pilot_overview.py $P               # fires and stations only, no Earth Engine
python scripts/04_insat_aod.py config $P --mdapi-dir PATH   # run mdapi.py there, then:
python scripts/04_insat_aod.py grid $P
python scripts/05_build_dataset.py $P             # add --aod merra2 to go without INSAT
python scripts/06_train_aqi.py $P                 # set validation.holdout_start inside your period
python scripts/07_map_aqi.py 2021-11-05
python scripts/08_hcho_hotspots.py $P
python scripts/pilot_hcho.py $P                   # one season: before and during burning
```

All settings are in [configs/default.yaml](configs/default.yaml).

## Layout

```
configs/      study settings: grid, period, model, thresholds, regions
docs/         data sources and licences, methods, research plan
notebooks/    data tour, surface AQI, HCHO hotspots (synthetic data by default)
scripts/      numbered steps from download to maps, and the demo
src/aqi_india/  the library: data access, AQI, features, model, HCHO analysis, plots
tests/        run without accounts or network
```

## Licence and credit

Code is under the [MIT License](LICENSE). It does not cover the data, which stays under each provider's terms. To cite the software, see [CITATION.cff](CITATION.cff). To take part, see [CONTRIBUTING.md](CONTRIBUTING.md).

The research questions come from a problem statement of the Bharatiya Antariksh Hackathon 2026, used here only as a brief. This project is not affiliated with ISRO, CPCB or any data provider, and its maps are not official air quality information.
