# Calibration Processing

## Description

This package is designed for processing Scintrex CG-6 and CG-5 gravimeter data, calculating calibration parameters, and generating reports. It supports both relative and absolute measurements, automatic drift and calibration fitting.

## Features

- Load and process CG-6 and CG-5 data files (format is auto-detected per file)
- Merge relative and absolute measurements
- Automatic drift and calibration fitting
- Calculation of parameters and their uncertainties
- Generation of summary tables and Excel reports

## Installation

```bash
pip install .
```

## Usage

### Command Line

```bash
calibration.py --relative data/relative/*.dat --absolute data/absolute.xlsx
```

### Pillar gradient models and meter positions

Harmonic models of the field above the pillars (JSON written by the
`gravity_gradient` package, format `gravity_gradient.harmonic/1`) can be loaded
with `--gradient_models`: files, directories of `<STATION>.json`, or
`STATION=file.json` items. The transfer of the absolute value from `h_eff` to
`--meter_height` then uses the model of the station instead of `a`, `b`.

With `--positions positions.csv` (columns `Station, meter, x, y` or
`Station, meter, r, azimuth` in metres and degrees from the pillar x axis,
optional `z`) every reading is reduced to the mark centre,
`g(0, 0, z) - g(x, y, z)`, at its recorded instrument height. `meter` is
matched against the end of the serial number (e.g. `0527`).

```bash
calibration.py --relative data/relative/*.dat --absolute data/absolute.xlsx \
    --gradient_models P01=models/P01.json P02=models/P02.json \
    --positions positions.csv --fix-station P05
```

### GUI Mode

If no arguments are provided, a dialog window will open for file selection.

## Requirements

- Python 3.8+
- pandas
- openpyxl
- tabulate
- statsmodels

## Project Structure

- `scripts/calibration.py` — main script for data processing
- `functions/` — module with loading, processing, and calculation functions
- `data/` — example data structure for processing

## Author

Roman Sermiagin  
roman.sermiagin@gmail.com

## License

MIT License
