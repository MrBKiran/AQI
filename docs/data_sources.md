# Data sources, licences and access

Checked on 27 December 2026 against the linked pages. Terms change, so read the provider's page before you use or publish anything. Points that could not be confirmed are listed [at the end](#still-to-confirm).

## Sign-ups you need

Nobody can do these for you: each means accepting terms in your own name.

| # | Service | What to do | Cost and limits |
|---|---|---|---|
| 1 | **Google Earth Engine** | Create a Google Cloud project, register it for noncommercial use, set `EE_PROJECT` | Free for research. [Community tier](https://developers.google.com/earth-engine/guides/noncommercial_tiers): 150 EECU-hours a month; Contributor tier: 1,000, needs a billing account. Eligibility is re-verified yearly |
| 2 | **NASA FIRMS** | [Request a map key](https://firms.modaps.eosdis.nasa.gov/api/map_key/), set `FIRMS_MAP_KEY` | Free. 5,000 transactions per 10 minutes |
| 3 | **OpenAQ** | [Register](https://explore.openaq.org/register), set `OPENAQ_API_KEY` | Free tier: [60 requests a minute, 2,000 an hour](https://docs.openaq.org/using-the-api/rate-limits). One key per person |
| 4 | **MOSDAC (ISRO)** | [Sign up](https://mosdac.gov.in/signup/) and wait for approval, download [mdapi](https://www.mosdac.gov.in/downloadapi-manual), set `MOSDAC_USERNAME` and `MOSDAC_PASSWORD` | Free. 5,000 files a day. Three wrong passwords lock the account for an hour |

Optional, and not used by any script yet: [NCMRWF](https://rds.ncmrwf.gov.in/) for IMDAA, and [NASA Earthdata](https://urs.earthdata.nasa.gov/) for MERRA-2 files.

### Earth Engine login on a server or cloud session

`earthengine authenticate` needs a browser. Where there is none, use a [service account](https://developers.google.com/earth-engine/guides/service_account) in your registered project:

1. Enable the [Earth Engine API](https://console.cloud.google.com/apis/library/earthengine.googleapis.com) on the project.
2. Under [IAM & Admin > Service accounts](https://console.cloud.google.com/iam-admin/serviceaccounts), create an account and give it the roles **Earth Engine Resource Viewer** and **Service Usage Consumer**.
3. Open the account, then **Keys > Add key > Create new key > JSON**.
4. Encode the file as one line with `base64 -w0 key.json` (macOS: `base64 -i key.json`) and set the result as `EE_SERVICE_ACCOUNT_KEY`. Then delete the file.

The key lets anyone act as that account, so keep it to these two roles and delete it in the console if it leaks.

## Sources

| Data | Product and variable | Resolution | From | Licence or terms |
|---|---|---|---|---|
| TROPOMI HCHO | [`COPERNICUS/S5P/OFFL/L3_HCHO`](https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_S5P_OFFL_L3_HCHO), tropospheric column | 0.01° resampled, daily | Dec 2018 | Copernicus Sentinel Data Terms and Conditions |
| TROPOMI NO2 | [`.../L3_NO2`](https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_S5P_OFFL_L3_NO2), tropospheric column | same | Jun 2018 | same |
| TROPOMI SO2 | [`.../L3_SO2`](https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_S5P_OFFL_L3_SO2), vertical column | same | Dec 2018 | same |
| TROPOMI CO, O3 | `.../L3_CO`, `.../L3_O3`, total columns | same | 2018 | same |
| INSAT-3D AOD | MOSDAC `3DIMG_L2G_AOD`, 550 nm ([algorithm document](https://www.mosdac.gov.in/docs/INSAT_AOD_ATBD_revised.doc.pdf)) | 0.1°, up to six scans a day, 06:00 to 08:30 UTC | see catalogue | [MOSDAC guidelines](https://www.mosdac.gov.in/look/DOCS/mosdac-data-guidelines_english.pdf): **raw products may not be redistributed**; value-added products may. Citing the product DOI and "Data Source MOSDAC/SAC/ISRO" is mandatory |
| Meteorology | [`ECMWF/ERA5/HOURLY`](https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_HOURLY): temperature, dewpoint, 10 m and 100 m wind, pressure, rain, boundary layer height | 0.25°, hourly | 1940 | Copernicus C3S licence. Credit: "Contains modified Copernicus Climate Change Service information [year]" |
| Stand-in AOD | [`NASA/GSFC/MERRA/aer/2`](https://developers.google.com/earth-engine/datasets/catalog/NASA_GSFC_MERRA_aer_2), `TOTEXTTAU` | same | 1980 | NASA open data |
| Fires | [FIRMS](https://firms.modaps.eosdis.nasa.gov/api/area/csv) `MODIS_SP`, `VIIRS_SNPP_SP` | 1 km, 375 m | 2000, 2012 | NASA open data; cite FIRMS |
| CPCB stations | [OpenAQ archive](https://docs.openaq.org/docs/accessing-openaq-archive-data) on AWS Open Data | hourly or finer | about 2015 | Licence is set per source, see `licences` in `stations.parquet`. Credit both CPCB and [OpenAQ](https://docs.openaq.org/about/terms) |
| Map outline | [Natural Earth](https://www.naturalearthdata.com/) 1:10m, India point of view | 1:10m | n/a | Public domain |

### Other sources of CPCB data

- [Princeton archive, 2015 to 2019](https://datacommons.princeton.edu/discovery/catalog/doi-10-34770-60j3-yp02), DOI 10.34770/60j3-yp02: hourly PM2.5, PM10, SO2, NO2 and O3, clearly licensed **CC BY 4.0**. It is the safest choice for sharing station data, but overlaps TROPOMI for only about a year and has no CO.
- [CPCB's own portal](https://app.cpcbccr.com/ccr/) offers manual downloads and is the reference for checking OpenAQ.
- [data.gov.in](https://www.data.gov.in/resource/real-time-air-quality-index-various-locations) carries current values, not a history.

## Rules this project follows

- No raw or gridded input data is committed or redistributed.
- Credentials stay in the environment. The MOSDAC client needs a password in `config.json`: the script writes that file readable by you only, and you should delete it afterwards.
- Every published map or table credits its sources.
- Maps use the India point-of-view outline. Indian law expects maps to show the boundary as depicted by the Survey of India, so compare against it before publishing.

## Gaps in the OpenAQ archive

On 28 December 2026, of the 609 Indian reference stations that OpenAQ lists:

| Year | Stations with any daily file | With 180 days or more |
|---|---|---|
| 2019 | 183 | 57 |
| 2020 | 245 | 198 |
| 2021 | 299 | 125 |
| 2022 | 338 | 4 |
| 2023 | 8 | 8 |
| 2024 | 8 | 6 |
| 2025 | 489 | 466 |

The station list's first and last dates do not show these gaps, so count files. This project therefore trains on 2019 to 2022 and holds out 2025. Data for 2023 and 2024 would have to come from CPCB's portal. Almost none of the listed stations state a licence.

## First real data (October and November 2021)

`scripts/pilot_overview.py` needs only the FIRMS and OpenAQ keys. For these two months 289 stations had data, giving 11,000 station-days with an AQI. MODIS and VIIRS differ by more than four times in fire counts, as expected from their pixel sizes, so never mix them.

## Still to confirm

| Point | Why | How to settle it |
|---|---|---|
| Variable names inside INSAT AOD files | The algorithm document does not give them; the names in `insat.py` come from other users' code | Open one real file. The reader lists what it finds if the names differ |
| INSAT AOD resolution and wavelength | The algorithm document says 0.1° and 550 nm; another project reports that the catalogue says 4 km and 650 nm | Ask MOSDAC, or check file metadata |
| Units of NO2 and SO2 in OpenAQ records from 2025 on | They are labelled ppb, and CO beside them has a wrong label | Compare one station with CPCB's portal before using 2025 data |
| Whether OpenAQ archive stamps mark the end of the hour | Assumed in `openaq.py` | Compare one station with CPCB's portal |
| IMDAA terms | The NCMRWF pages did not load for us | Read them after signing in |
