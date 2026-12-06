# Crop Yield Monitor

A Python and PostgreSQL application for recording and analyzing crop-harvester telemetry. The system calculates moisture-normalized yield, identifies possible sensor anomalies, classifies yield zones, and estimates post-harvest drying risk.

## Features

- **Moisture-normalized yield:** Converts mass flow, harvester speed, and header width into yield in kilograms per hectare.
- **Yield classification:** Groups readings into low, medium, and high productivity zones.
- **Sensor diagnostics:** Flags readings with implausible moisture, stopped-machine flow, or sudden flow changes.
- **Drying-risk evaluation:** Estimates low, moderate, or high drying urgency from moisture above the crop target.
- **PostgreSQL integration:** Loads fields and calibration settings and persists processed readings using parameterized queries.

## Project Structure

| File | Purpose |
| --- | --- |
| [`pg_yield_monitor.py`](pg_yield_monitor.py) | Domain models, yield and risk calculations, diagnostic checks, and PostgreSQL repository |
| [`README.md`](README.md) | Project documentation |
| [`LICENSE`](LICENSE) | MIT license |

## Core Classes

| Class | Responsibility |
| --- | --- |
| `SensorReading` | Stores a timestamped harvester reading and GPS position |
| `CalibrationConfig` | Stores field calibration and yield-classification thresholds |
| `YieldCalculator` | Calculates moisture-normalized yield in kg/ha |
| `YieldClassifier` | Maps yield values to `LOW`, `MEDIUM`, or `HIGH` |
| `SensorDiagnostics` | Applies sensor quality and outlier checks |
| `SpoilageRiskEvaluator` | Assigns a post-harvest drying-risk level |
| `PgYieldRepository` | Reads and writes project data through PostgreSQL |

## Calculations and Diagnostics

### Moisture-normalized yield

Yield is calculated from calibrated mass flow, normalized moisture, harvester speed, and header width:

```text
yield (kg/ha) = normalized flow (kg/s) / harvested area (ha/s)
```

Readings with an inactive header or a speed of 0.1 m/s or less do not produce a yield value.

### Yield zones

The default thresholds are:

| Tier | Rule |
| --- | --- |
| `LOW` | Yield below 3,000 kg/ha |
| `MEDIUM` | Yield from 3,000 to 5,500 kg/ha |
| `HIGH` | Yield above 5,500 kg/ha |

### Sensor status

| Diagnostic | Condition |
| --- | --- |
| `MOISTURE_OUT_OF_RANGE` | Moisture is below 5% or above 45% |
| `FLOW_WHILE_STOPPED` | Flow is at least 1.5 kg/s while speed is 0.2 m/s or less |
| `SUDDEN_FLOW_SPIKE` | Flow changes by more than 8 kg/s from the previous reading |

A reading that triggers a check is stored as `FLAGGED_OUTLIER`; readings that pass are stored as `VALID`.

### Drying risk

| Risk | Excess moisture over the crop target |
| --- | --- |
| `LOW_RISK` | 1.5 percentage points or less |
| `MODERATE_RISK` | More than 1.5 percentage points |
| `HIGH_RISK` | More than 3.5 percentage points |

## Database

The application uses PostgreSQL and expects the following tables:

| Table | Purpose |
| --- | --- |
| `fields` | Field name, crop type, and target moisture |
| `calibration_profiles` | Header width and gain/offset calibration by field |
| `yield_readings` | GPS telemetry, calculated yield, zone, diagnostic status, and drying risk |

The repository provides these operations:

- `get_fields()` loads fields and calibration profiles.
- `get_last_flow()` loads the most recent flow value.
- `save_reading()` persists a processed reading.
- `get_readings_for_field()` retrieves readings for a field.

## Requirements

- Python 3.10 or later
- PostgreSQL
- Python package: `psycopg`

Install the PostgreSQL driver with:

```powershell
python -m pip install psycopg[binary]
```

## Setup

1. Create a PostgreSQL database and the `fields`, `calibration_profiles`, and `yield_readings` tables.
2. Update the database connection settings in [`pg_yield_monitor.py`](pg_yield_monitor.py) or configure them through environment variables in a future revision.
3. Do not commit database credentials to source control.
4. Run the application entry point:

```powershell
python pg_yield_monitor.py
```

The current entry point connects to PostgreSQL, lists available fields, and prints the last three readings for the first field.

## Example Usage

```python
from pg_yield_monitor import (
    CalibrationConfig,
    SensorReading,
    YieldCalculator,
)

reading = SensorReading(
    field_id=1,
    profile_id=1,
    recorded_at=1700000000,
    latitude=-17.824858,
    longitude=31.053028,
    speed_mps=3.0,
    mass_flow_kgps=4.5,
    moisture_pct=14.0,
    header_active=True,
)

config = CalibrationConfig(
    header_width_m=6.0,
    target_moisture_pct=12.5,
)

yield_kg_per_ha = YieldCalculator().calculate_yield_kg_per_ha(
    reading,
    config,
)

print(f"{yield_kg_per_ha} kg/ha")
```

## License

This project is available under the [MIT License](LICENSE).

## Authors and Contributors

- **davy-cpu** - Main creator
- **jamesbanya72-tech** - Contributor
