# pyforeca

[![CI](https://github.com/foreca-dev/pyforeca/actions/workflows/ci.yml/badge.svg)](https://github.com/foreca-dev/pyforeca/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Async Python client for the [Foreca Weather API](https://developer.foreca.com) —
current conditions, hourly and daily forecasts, air quality and location lookup,
with typed models and `aiohttp` under the hood.

A full walkthrough, including a pandas example, is in the
[Python quickstart](https://developer.foreca.com/docs/quickstart/python#pyforeca).

## Getting an API key

Create a free account at [developer.foreca.com](https://developer.foreca.com), pick a plan,
and copy your key from **My API**. The Freemium plan is free for non-commercial use
(hobbyist, student, and research projects); commercial use, a larger quota, or the rest of
Foreca's weather products need a [paid plan](https://business.foreca.com/weather-api/pricing).

## Install

```bash
pip install pyforeca
```

## Usage

```python
import asyncio
from pyforeca import ForecaApiClient, format_location

async def main() -> None:
    async with ForecaApiClient("YOUR_API_KEY") as client:
        location = format_location(lon=24.94, lat=60.17)

        current = await client.current(location)
        print(current.temperature, current.symbol_phrase)

        daily = await client.forecast_daily(location, periods=7)
        hourly = await client.forecast_hourly(location, periods=24)
        air_quality = await client.air_quality_hourly(location, periods=1)

asyncio.run(main())
```

Pass an existing `aiohttp.ClientSession` as `session=` to share one with your
application; the client then leaves closing it to you.

| Method | Endpoint |
|---|---|
| `location_info(location)` | [`/api/v1/location/{location}`](https://developer.foreca.com/docs/point-forecasts#location-info) |
| `current(location)` | [`/api/v1/current/{location}`](https://developer.foreca.com/docs/point-forecasts#current) |
| `observation_latest(location, precipitation=None)` | [`/api/v1/observation/latest/{location}`](https://developer.foreca.com/docs/point-forecasts#observations) |
| `observations_latest(location, stations=None, precipitation=None)` | [`/api/v1/observation/latest/{location}`](https://developer.foreca.com/docs/point-forecasts#observations) |
| `forecast_minutely(location)` | [`/api/v1/forecast/minutely/{location}`](https://developer.foreca.com/docs/point-forecasts#nowcast-short) |
| `forecast_15minutely(location, periods, dataset)` | [`/api/v1/forecast/15minutely/{location}`](https://developer.foreca.com/docs/point-forecasts#nowcast-long) |
| `forecast_hourly(location, periods, dataset)` | [`/api/v1/forecast/hourly/{location}`](https://developer.foreca.com/docs/point-forecasts#hourly) |
| `forecast_3hourly(location, periods, dataset)` | [`/api/v1/forecast/3hourly/{location}`](https://developer.foreca.com/docs/point-forecasts#three-hourly) |
| `forecast_daily(location, periods, dataset, ensemble=False)` | [`/api/v1/forecast/daily/{location}`](https://developer.foreca.com/docs/point-forecasts#daily) |
| `air_quality_hourly(location, periods)` | [`/api/v1/air-quality/forecast/hourly/{location}`](https://developer.foreca.com/docs/air-quality#hourly) |
| `air_quality_daily(location, periods)` | [`/api/v1/air-quality/forecast/daily/{location}`](https://developer.foreca.com/docs/air-quality#daily) |

Each endpoint links to its parameters and response fields in the
[API documentation](https://developer.foreca.com).

`location` is `"longitude,latitude"` (longitude first) or a Foreca location id.
The API rounds most values to whole numbers; pass `rounding=0` to `current`,
`observation_latest` and the forecast calls for decimals. With
`precipitation="latest"`, `observation_latest` also returns the station's latest
precipitation accumulations; with `precipitation="hourly"`, the past day's
one-hour accumulations, each with its precipitation type.
`observation_latest` returns the closest station the API picks;
`observations_latest` returns all of them, closest first (three by default, up
to six with `stations=6`). Each observation has the station's `distance_km` and
`direction` from the location. With `dataset="full"` and `ensemble=True`,
`forecast_daily` also returns the ensemble percentiles of each day's maximum and minimum temperature and
precipitation accumulation.
`forecast_minutely` returns a list whose `resolution` is 1 (minutes) where the
forecast is a radar nowcast and 60 elsewhere.
`Symbol.parse("d421")` decodes weather symbol codes; see the
[symbol reference](https://developer.foreca.com/resources).

Errors: `ForecaAuthError` (key rejected), `ForecaProductUnavailableError` (the
key is valid but its plan lacks the product), `ForecaRateLimitError` (HTTP 429),
`ForecaConnectionError` (network/timeout), all subclasses of `ForecaError`.
When the per-second limit answers 429 with a `Retry-After` of up to 5 seconds,
the client waits that long and retries once before raising
`ForecaRateLimitError`; its `error` and `retry_after` attributes carry the
API's error code and wait time.

## Attribution

Applications displaying Foreca data must attribute Foreca — see the
[logo and attribution requirements](https://business.foreca.com/logo).

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e . pytest pytest-asyncio
.venv/bin/pytest
```

Maintained by [Foreca](https://business.foreca.com) in the
[foreca-dev](https://github.com/foreca-dev) organization. Released under the
[MIT License](LICENSE).
