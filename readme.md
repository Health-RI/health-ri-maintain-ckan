# CKAN Deduplication

This repository contains a CKAN deduplication job that can run either as a local script or as a timer-triggered Azure Function.

The job:

- fetches active datasets from CKAN
- extracts `uri` from the top level or from `extras`
- groups datasets by `uri`
- keeps the most recently modified dataset per duplicate group
- soft-deletes the older duplicates

## Local setup

Install dependencies:

```bash
pip install -r requirements.txt
```

Copy the example local settings file if you want to run the Azure Function locally:

```bash
cp local.settings.json.example local.settings.json
```

Populate these values:

- `CKAN_BASE_URL`
- `CKAN_API_KEY`
- `CKAN_DRY_RUN`
- `CKAN_TIMER_SCHEDULE`

Run the original script locally:

```bash
python deduplicate_ckan.py
```

Run tests:

```bash
pytest
```

## Azure Function

The Azure Function entrypoint lives in `function_app.py` and uses a timer trigger.

Required Azure Function app settings:

- `FUNCTIONS_WORKER_RUNTIME=python`
- `CKAN_BASE_URL`
- `CKAN_DRY_RUN`
- `CKAN_PAGE_SIZE`
- `CKAN_STATE_QUERY`
- `CKAN_TIMER_SCHEDULE`

`CKAN_API_KEY` is only required when `CKAN_DRY_RUN=false`.

Recommended timer schedule:

```text
0 0 1 * * *
```

That runs daily at `01:00 UTC`.

## Deployment target

This project was prepared for two Azure Function Apps:

- `healthri-uac`
- `healthri`

Both live in `westeurope` and should be configured with separate app settings.
