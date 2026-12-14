import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from pyforeca import (
    ForecaApiClient,
    ForecaAuthError,
    ForecaError,
    ForecaProductUnavailableError,
    ForecaRateLimitError,
    Observation,
    ObservedHourlyPrecipitation,
    ObservedPrecipitation,
    Symbol,
    format_location,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _fixture(name: str) -> dict[str, Any]:
    """Load a response recorded from the live API."""
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text())
    return data


CURRENT_PAYLOAD = {
    "current": {
        "time": "2026-09-01T17:00+03:00",
        "symbol": "d200",
        "symbolPhrase": "partly cloudy",
        "temperature": 17.4,
        "feelsLikeTemp": 16.9,
        "relHumidity": 62,
        "dewPoint": 10.1,
        "windSpeed": 4.2,
        "windDir": 210,
        "windDirString": "SW",
        "windGust": 8.0,
        "precipProb": 5,
        "precipRate": 0,
        "cloudiness": 40,
        "thunderProb": 0,
        "uvIndex": 2,
        "pressure": 1013.2,
        "visibility": 20000,
        "someFutureField": "ignored",
    }
}

HOURLY_PAYLOAD = {
    "forecast": [
        {
            "time": "2026-09-01T18:00+03:00",
            "symbol": "d300",
            "temperature": 16.0,
            "feelsLikeTemp": 15.2,
            "windSpeed": 3.9,
            "windGust": 7.1,
            "windDir": 200,
            "precipProb": 10,
            "precipAccum": 0.0,
        }
    ]
}

DAILY_PAYLOAD = {
    "forecast": [
        {
            "date": "2026-09-02",
            "symbol": "d310",
            "maxTemp": 18.0,
            "minTemp": 9.0,
            "precipAccum": 1.2,
            "maxWindSpeed": 6.0,
            "windDir": 225,
            "uvIndex": 3,
        }
    ]
}

AIR_QUALITY_PAYLOAD = {
    "forecast": [
        {
            "time": "2026-09-01T18:00+03:00",
            "pollutant": "Ozone",
            "pollutantPhrase": "Ozone",
            "AQI": 23,
            "AQI_CO": 2,
            "AQI_NO2": 5,
            "AQI_O3": 23,
            "AQI_SO2": 1,
            "AQI_PM10": 8,
            "AQI_PM2P5": 11,
        }
    ]
}

AIR_QUALITY_DAILY_PAYLOAD = {
    "forecast": [
        {
            "date": "2026-09-01",
            "AQI": 37,
            "pollutant": "Ozone",
            "pollutantPhrase": "Ozone",
            "AQI_CO": 1,
            "AQI_NO2": 8,
            "AQI_GO3": 37,
            "AQI_SO2": 0,
            "AQI_PM2P5": 21,
            "AQI_PM10": 8,
        },
        {
            "date": "2026-09-02",
            "AQI": 34,
            "pollutant": "Ozone",
            "pollutantPhrase": "Ozone",
            "AQI_GO3": 34,
        },
    ]
}

OBSERVATION_PAYLOAD = {
    "observations": [
        {
            "time": "2026-09-01T16:50+03:00",
            "station": "Helsinki Kaisaniemi",
            "distance": "2 km NE",
            "elevation": 3,
            "latitude": 60.18,
            "longitude": 24.94,
            "symbol": "d200",
            "temperature": 18.9,
            "feelsLikeTemp": 18.4,
            "relHumidity": 71,
            "pressure": 1007.2,
            "visibility": 30000,
            "windSpeed": 3.1,
            "windDir": 205,
            "windDirString": "SSW",
            "windGust": 6.4,
            "snowDepth": 0,
        }
    ]
}

LOCATION_PAYLOAD = {
    "id": 100658225,
    "name": "Helsinki",
    "country": "Finland",
    "timezone": "Europe/Helsinki",
    "lon": 24.94,
    "lat": 60.17,
    "adminArea": "Uusimaa",
}

seen_requests: list[web.Request] = []


def _json_handler(payload: dict[str, Any]) -> Any:
    async def handler(request: web.Request) -> web.Response:
        seen_requests.append(request)
        return web.json_response(payload)

    return handler


RATE_LIMITED_HEADERS = {
    "Retry-After": "1",
    "X-RateLimit-Limit": "10",
    "X-RateLimit-Remaining": "0",
    "X-RateLimit-Reset": "1793969952",
}


def _too_many_requests(
    payload: dict[str, Any], headers: dict[str, str], successes_after: int | None = None
) -> Any:
    """Answer 429, or 200 with CURRENT_PAYLOAD from request `successes_after` on."""

    async def handler(request: web.Request) -> web.Response:
        seen_requests.append(request)
        if successes_after is not None and len(seen_requests) > successes_after:
            return web.json_response(CURRENT_PAYLOAD)
        return web.json_response(payload, status=429, headers=headers)

    return handler


async def _error_handler(request: web.Request) -> web.Response:
    return web.Response(status=int(request.match_info["status"]))


async def _product_unavailable_handler(request: web.Request) -> web.Response:
    return web.json_response(
        {"error": "product_unavailable", "message": "Product unavailable on your plan."},
        status=403,
    )


async def _legacy_product_unavailable_handler(request: web.Request) -> web.Response:
    return web.json_response({"message": "Product unavailable"}, status=403)


@pytest.fixture
async def server() -> AsyncIterator[TestServer]:
    app = web.Application()
    app.router.add_get("/api/v1/current/{loc}", _json_handler(CURRENT_PAYLOAD))
    app.router.add_get("/api/v1/forecast/hourly/{loc}", _json_handler(HOURLY_PAYLOAD))
    app.router.add_get("/api/v1/forecast/daily/{loc}", _json_handler(DAILY_PAYLOAD))
    app.router.add_get("/api/v1/location/{loc}", _json_handler(LOCATION_PAYLOAD))
    app.router.add_get(
        "/api/v1/air-quality/forecast/hourly/{loc}", _json_handler(AIR_QUALITY_PAYLOAD)
    )
    app.router.add_get(
        "/api/v1/air-quality/forecast/daily/{loc}",
        _json_handler(AIR_QUALITY_DAILY_PAYLOAD),
    )
    app.router.add_get(
        "/api/v1/forecast/minutely/{loc}",
        _json_handler(_fixture("forecast_minutely.json")),
    )
    app.router.add_get(
        "/noradar/api/v1/forecast/minutely/{loc}",
        _json_handler(_fixture("forecast_minutely_without_radar.json")),
    )
    app.router.add_get(
        "/api/v1/forecast/3hourly/{loc}",
        _json_handler(_fixture("forecast_3hourly_full.json")),
    )
    app.router.add_get(
        "/api/v1/forecast/15minutely/{loc}",
        _json_handler(_fixture("forecast_15minutely_full.json")),
    )
    app.router.add_get(
        "/prec/api/v1/observation/latest/{loc}",
        _json_handler(_fixture("observation_latest_prec.json")),
    )
    app.router.add_get(
        "/prec2/api/v1/observation/latest/{loc}",
        _json_handler(_fixture("observation_latest_prec2.json")),
    )
    app.router.add_get(
        "/prec-r0/api/v1/observation/latest/{loc}",
        _json_handler(_fixture("observation_latest_prec_rounding0.json")),
    )
    app.router.add_get(
        "/r0/api/v1/current/{loc}", _json_handler(_fixture("current_rounding0.json"))
    )
    app.router.add_get(
        "/r0/api/v1/forecast/daily/{loc}",
        _json_handler(_fixture("forecast_daily_full_rounding0.json")),
    )
    app.router.add_get(
        "/ens/api/v1/forecast/daily/{loc}",
        _json_handler(_fixture("forecast_daily_full_ensemble.json")),
    )
    app.router.add_get(
        "/api/v1/observation/latest/{loc}", _json_handler(OBSERVATION_PAYLOAD)
    )
    app.router.add_get(
        "/empty/api/v1/observation/latest/{loc}", _json_handler({"observations": []})
    )
    app.router.add_get(
        "/stations/api/v1/observation/latest/{loc}",
        _json_handler(_fixture("observation_latest_stations6.json")),
    )
    app.router.add_get("/usage/month/{month}", _json_handler(USAGE_PAYLOAD))
    app.router.add_get("/nodaily/usage/month/{month}", _json_handler({"hits": 7}))
    app.router.add_get("/error/api/v1/current/{status},0", _error_handler)
    rate_limited = _fixture("rate_limited.json")
    app.router.add_get(
        "/flaky/api/v1/current/{loc}",
        _too_many_requests(rate_limited, RATE_LIMITED_HEADERS, successes_after=1),
    )
    app.router.add_get(
        "/limited/api/v1/current/{loc}",
        _too_many_requests(rate_limited, RATE_LIMITED_HEADERS),
    )
    app.router.add_get(
        "/slow/api/v1/current/{loc}",
        _too_many_requests(rate_limited, {**RATE_LIMITED_HEADERS, "Retry-After": "60"}),
    )
    app.router.add_get(
        "/quota/api/v1/current/{loc}",
        _too_many_requests({"error": "daily_quota_exceeded"}, {}),
    )
    app.router.add_get(
        "/noplan/api/v1/air-quality/forecast/hourly/{loc}", _product_unavailable_handler
    )
    app.router.add_get(
        "/legacy-noplan/api/v1/air-quality/forecast/hourly/{loc}",
        _legacy_product_unavailable_handler,
    )
    test_server = TestServer(app)
    await test_server.start_server()
    seen_requests.clear()
    yield test_server
    await test_server.close()


def _client(server: TestServer, path_prefix: str = "") -> ForecaApiClient:
    return ForecaApiClient("test-key", base_url=f"http://{server.host}:{server.port}{path_prefix}")


async def test_current(server: TestServer) -> None:
    async with _client(server) as client:
        current = await client.current("24.94,60.17")
    assert current.temperature == 17.4
    assert current.symbol == "d200"
    assert current.feels_like_temp == 16.9
    assert current.wind_dir_str == "SW"
    assert current.pressure == 1013.2
    assert seen_requests[0].headers["Authorization"] == "Bearer test-key"


async def test_forecast_hourly(server: TestServer) -> None:
    async with _client(server) as client:
        hours = await client.forecast_hourly("24.94,60.17")
    assert len(hours) == 1
    assert hours[0].temperature == 16.0
    assert hours[0].precip_accum == 0.0
    assert seen_requests[0].query["periods"] == "24"
    assert seen_requests[0].query["dataset"] == "standard"


async def test_forecast_daily(server: TestServer) -> None:
    async with _client(server) as client:
        days = await client.forecast_daily("24.94,60.17", periods=7)
    assert len(days) == 1
    assert days[0].max_temp == 18.0
    assert days[0].min_temp == 9.0


async def test_air_quality_hourly(server: TestServer) -> None:
    async with _client(server) as client:
        aq = await client.air_quality_hourly("24.94,60.17", periods=1)
    assert len(aq) == 1
    assert aq[0].aqi == 23
    assert aq[0].aqi_pm2p5 == 11
    assert aq[0].pollutant == "Ozone"
    assert seen_requests[0].query["periods"] == "1"


async def test_air_quality_daily(server: TestServer) -> None:
    async with _client(server) as client:
        days = await client.air_quality_daily("24.94,60.17")
    assert len(days) == 2
    assert days[0].date == "2026-09-01"
    assert days[0].aqi == 37
    assert days[0].aqi_o3 == 37
    assert days[1].aqi == 34
    assert seen_requests[0].query["periods"] == "4"


async def test_location_info(server: TestServer) -> None:
    async with _client(server) as client:
        location = await client.location_info("24.94,60.17")
    assert location.name == "Helsinki"
    assert location.timezone == "Europe/Helsinki"


@pytest.mark.parametrize(
    ("status", "exception"),
    [(401, ForecaAuthError), (403, ForecaAuthError), (429, ForecaRateLimitError), (500, ForecaError)],
)
async def test_error_statuses(
    server: TestServer, status: int, exception: type[Exception]
) -> None:
    async with _client(server, "/error") as client:
        with pytest.raises(exception):
            await client.current(f"{status},0")


async def test_rate_limited_request_waits_and_retries(
    server: TestServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test a 429 rate_limited waits Retry-After once, then succeeds."""
    waits: list[float] = []

    async def record_wait(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr("pyforeca.client.sleep", record_wait)
    async with _client(server, "/flaky") as client:
        current = await client.current("24.94,60.17")
    assert current.temperature == 17.4
    assert waits == [1.0]
    assert len(seen_requests) == 2


@pytest.mark.parametrize(
    ("prefix", "requests", "waits", "error", "retry_after"),
    [
        pytest.param("/limited", 2, [1.0], "rate_limited", 1.0, id="still_limited"),
        pytest.param("/slow", 1, [], "rate_limited", 60.0, id="wait_too_long"),
        pytest.param("/quota", 1, [], "daily_quota_exceeded", None, id="daily_quota"),
    ],
)
async def test_rate_limit_raises(
    server: TestServer,
    monkeypatch: pytest.MonkeyPatch,
    prefix: str,
    requests: int,
    waits: list[float],
    error: str,
    retry_after: float | None,
) -> None:
    """Test which 429 responses are retried before ForecaRateLimitError."""
    seen_waits: list[float] = []

    async def record_wait(seconds: float) -> None:
        seen_waits.append(seconds)

    monkeypatch.setattr("pyforeca.client.sleep", record_wait)
    async with _client(server, prefix) as client:
        with pytest.raises(ForecaRateLimitError) as err:
            await client.current("24.94,60.17")
    assert err.value.error == error
    assert err.value.retry_after == retry_after
    assert len(seen_requests) == requests
    assert seen_waits == waits


@pytest.mark.parametrize("prefix", ["/noplan", "/legacy-noplan"])
async def test_product_not_on_plan(server: TestServer, prefix: str) -> None:
    """Test both the current and the legacy 403 body for a product off the plan."""
    async with _client(server, prefix) as client:
        with pytest.raises(ForecaProductUnavailableError) as err:
            await client.air_quality_hourly("24.94,60.17")
    assert not isinstance(err.value, ForecaAuthError)


def test_format_location_longitude_first() -> None:
    assert format_location(24.94, 60.17) == "24.94,60.17"


def test_symbol_parse() -> None:
    symbol = Symbol.parse("d421")
    assert symbol is not None
    assert symbol.is_day
    assert symbol.cloudiness == 4
    assert symbol.precip_rate == 2
    assert symbol.precip_type == 1

    night = Symbol.parse("n000")
    assert night is not None
    assert not night.is_day

    assert Symbol.parse("") is None
    assert Symbol.parse("x421") is None
    assert Symbol.parse("d42") is None
    assert Symbol.parse("d4a1") is None


@pytest.mark.parametrize(
    "location",
    [
        pytest.param("../../../admin/keys", id="path_escape"),
        pytest.param("60,25?periods=9999", id="query_injection"),
        pytest.param("60,25#frag", id="fragment"),
        pytest.param("..%2fadmin", id="percent_escape"),
        pytest.param("//evil.example.com/x", id="double_slash"),
        pytest.param("60,25/extra", id="extra_segment"),
        pytest.param("", id="empty"),
        pytest.param("Helsinki", id="place_name"),
    ],
)
async def test_location_injection_rejected(server: TestServer, location: str) -> None:
    """A location must never be able to escape the endpoint path or add query params."""
    async with _client(server) as client:
        for call in (
            client.location_info,
            client.current,
            client.forecast_hourly,
            client.forecast_daily,
            client.air_quality_hourly,
            client.air_quality_daily,
            client.observation_latest,
            client.forecast_minutely,
            client.forecast_15minutely,
            client.forecast_3hourly,
        ):
            with pytest.raises(ValueError):
                await call(location)
    assert not seen_requests


@pytest.mark.parametrize(
    "month",
    [
        pytest.param("../../../authorize/key", id="path_escape"),
        pytest.param("2026-09?group_by=endpoint", id="query_injection"),
        pytest.param("2026-09#frag", id="fragment"),
        pytest.param("..%2fauthorize", id="percent_escape"),
        pytest.param("//evil.example.com/x", id="double_slash"),
        pytest.param("2026-09/extra", id="extra_segment"),
        pytest.param("2026-9", id="unpadded"),
        pytest.param("", id="empty"),
    ],
)
async def test_usage_month_injection_rejected(server: TestServer, month: str) -> None:
    """A month must never be able to escape the endpoint path or add query params."""
    async with _client(server) as client:
        with pytest.raises(ValueError):
            await client.usage_month(month)
    assert not seen_requests


@pytest.mark.parametrize(
    "location",
    [
        pytest.param("24.94,60.17", id="coordinates"),
        pytest.param("-24.94,-60.17", id="negative_coordinates"),
        pytest.param("100658225", id="location_id"),
    ],
)
async def test_valid_locations_accepted(server: TestServer, location: str) -> None:
    """Coordinates and numeric location ids stay accepted."""
    async with _client(server) as client:
        await client.current(location)
    assert seen_requests


@pytest.mark.parametrize(
    ("lon", "lat"),
    [
        pytest.param(181.0, 0.0, id="lon_too_high"),
        pytest.param(0.0, 91.0, id="lat_too_high"),
        pytest.param(float("nan"), 0.0, id="lon_nan"),
        pytest.param(0.0, float("inf"), id="lat_inf"),
    ],
)
def test_format_location_rejects_out_of_range(lon: float, lat: float) -> None:
    """format_location must reject coordinates the API cannot represent."""
    with pytest.raises(ValueError):
        format_location(lon, lat)


async def test_forecast_minutely(server: TestServer) -> None:
    """Test the one-minute precipitation nowcast and its radar resolution."""
    async with _client(server) as client:
        steps = await client.forecast_minutely("-122.33,47.61")
    assert len(steps) == 60
    assert steps.resolution == 1
    assert steps[2].precip_rate == 0.3
    assert steps[2].time == "2026-11-06T06:58-08:00"
    assert steps[-1].precip_rate == 1.46


async def test_forecast_minutely_without_radar(server: TestServer) -> None:
    """Test the minutely forecast reports hourly resolution outside radar cover."""
    async with _client(server, "/noradar") as client:
        steps = await client.forecast_minutely("139.69,35.69")
    assert len(steps) == 60
    assert steps.resolution == 60


async def test_forecast_3hourly(server: TestServer) -> None:
    """Test the forecast in 3-hour steps with the full dataset."""
    async with _client(server) as client:
        steps = await client.forecast_3hourly(
            "24.94,60.17", periods=8, dataset="full", rounding=0
        )
    assert len(steps) == 8
    second = steps[1]
    assert second.time == "2026-11-06T17:00+02:00"
    assert second.symbol == "n100"
    assert second.precip_accum == 0
    assert second.snow_accum == 0
    assert second.solar_radiation == 0
    assert second.cloudiness == 19
    assert second.precip_type == "rain"
    assert seen_requests[0].query["periods"] == "8"
    assert seen_requests[0].query["dataset"] == "full"
    assert seen_requests[0].query["rounding"] == "0"

    seen_requests.clear()
    async with _client(server) as client:
        await client.forecast_3hourly("24.94,60.17")
    assert seen_requests[0].query["periods"] == "21"
    assert seen_requests[0].query["dataset"] == "standard"
    assert "rounding" not in seen_requests[0].query


async def test_observation_latest(server: TestServer) -> None:
    """Test the latest station observation."""
    async with _client(server) as client:
        obs = await client.observation_latest("24.94,60.17")
    assert obs is not None
    assert obs.station == "Helsinki Kaisaniemi"
    assert obs.distance == "2 km NE"
    assert obs.temperature == 18.9
    assert obs.wind_dir_str == "SSW"
    assert obs.snow_depth == 0
    assert obs.precipitation == []
    assert "prec" not in seen_requests[0].query
    assert "rounding" not in seen_requests[0].query


async def test_observation_latest_none_available(server: TestServer) -> None:
    """Test a location with no nearby station returns None rather than raising."""
    async with _client(server, "/empty") as client:
        obs = await client.observation_latest("24.94,60.17")
    assert obs is None


async def test_observations_latest(server: TestServer) -> None:
    """Test every station the API returns, closest first."""
    async with _client(server, "/stations") as client:
        observations = await client.observations_latest("24.9384,60.1699", stations=6)
    assert seen_requests[0].query["stations"] == "6"
    assert [(obs.station, obs.distance_km, obs.direction) for obs in observations] == [
        ("Helsinki Kaisaniemi", 1, "N"),
        ("Helsinki Kumpula", 4, "N"),
        ("Helsinki Harmaja", 7, "S"),
        ("Espoo Tapiola", 8, "W"),
        ("Helsinki-Vantaa", 18, "N"),
        ("Espoo Nuuksio", 24, "NW"),
    ]
    assert observations[2].temperature == -5


async def test_observations_latest_defaults(server: TestServer) -> None:
    """Test the API's own station count applies when none is asked for."""
    async with _client(server) as client:
        observations = await client.observations_latest("24.94,60.17")
    assert "stations" not in seen_requests[0].query
    assert [obs.station for obs in observations] == ["Helsinki Kaisaniemi"]


async def test_observations_latest_none_available(server: TestServer) -> None:
    """Test a location with no nearby station returns an empty list."""
    async with _client(server, "/empty") as client:
        assert await client.observations_latest("24.94,60.17") == []


@pytest.mark.parametrize("stations", [0, -1, 2.0, "6", True])
async def test_observations_latest_rejects_station_count(
    server: TestServer, stations: Any
) -> None:
    """Test a station count the API would silently replace is rejected."""
    async with _client(server) as client:
        with pytest.raises(ValueError, match="stations must be a positive integer"):
            await client.observations_latest("24.94,60.17", stations=stations)
    assert not seen_requests


@pytest.mark.parametrize(
    ("distance", "km", "direction"),
    [
        ("2 km NE", 2, "NE"),
        ("0 km W", 0, "W"),
        ("124 km S", 124, "S"),
        ("7 km", 7, None),
        ("7", None, None),
        ("", None, None),
        (None, None, None),
    ],
)
def test_observation_distance(
    distance: str | None, km: int | None, direction: str | None
) -> None:
    """Test the distance text splits into kilometres and a compass point."""
    obs = Observation(distance=distance)
    assert obs.distance_km == km
    assert obs.direction == direction


USAGE_PAYLOAD = {
    "apis": [
        {"name": "Weather API", "hits": 40},
        {"name": "Map API", "hits": 4},
        {"name": "Administrative", "hits": 0},
    ],
    "hits": 44,
    "daily": [
        {"date": "2026-09-01", "apis": [{"name": "Weather API", "hits": 23}]},
        {
            "date": "2026-09-03",
            "apis": [
                {"name": "Weather API", "hits": 17},
                {"name": "Map API", "hits": 4},
            ],
        },
        {"date": "2026-09-04"},
    ],
}


async def test_usage_month(server: TestServer) -> None:
    """Test the monthly usage counts and the per-day lookup."""
    async with _client(server) as client:
        usage = await client.usage_month("2026-09")
    assert usage.hits == 44
    assert len(usage.daily) == 3
    assert usage.hits_on("2026-09-01") == 23
    assert usage.hits_on("2026-09-03") == 21
    assert usage.hits_on("2026-09-02") == 0
    assert usage.daily[2].hits is None
    assert usage.hits_on("2026-09-04") == 0


async def test_usage_month_without_daily_breakdown(server: TestServer) -> None:
    """Test a month with no daily breakdown still reports a total."""
    async with _client(server, "/nodaily") as client:
        usage = await client.usage_month("2026-09")
    assert usage.hits == 7
    assert usage.daily == []
    assert usage.hits_on("2026-09-03") == 0

async def test_integral_percentages_are_typed_as_int(server: TestServer) -> None:
    """Test the percentage fields the API only ever reports as whole numbers.

    Measured over 290 forecast steps in five climates: precipProb and cloudiness
    are always integral, while thunderProb is not, so only the first two are
    narrowed to int.
    """
    async with _client(server) as client:
        hours = await client.forecast_hourly("24.94,60.17")
        days = await client.forecast_daily("24.94,60.17")
        current = await client.current("24.94,60.17")
    for value in (
        hours[0].precip_prob,
        hours[0].cloudiness,
        days[0].precip_prob,
        current.precip_prob,
        current.cloudiness,
    ):
        assert value is None or isinstance(value, int)


async def test_forecast_15minutely(server: TestServer) -> None:
    """Test the 15-minute forecast with the full dataset."""
    async with _client(server) as client:
        steps = await client.forecast_15minutely(
            "24.94,60.17", periods=12, dataset="full"
        )
    assert len(steps) == 12
    first = steps[0]
    assert first.time == "2026-11-06T11:00+02:00"
    assert first.symbol == "d200"
    assert first.temperature == 3
    assert first.feels_like_temp == -1
    assert first.precip_type == "rain"
    assert first.snow_rate == 0
    assert first.precip_rate == 0
    assert first.cloudiness == 66
    assert first.visibility == 10000
    assert first.wind_dir_str == "NW"
    assert seen_requests[0].query["periods"] == "12"
    assert seen_requests[0].query["dataset"] == "full"
    assert "rounding" not in seen_requests[0].query


async def test_forecast_15minutely_defaults(server: TestServer) -> None:
    """Test the 15-minute forecast asks for the API's default step count."""
    async with _client(server) as client:
        await client.forecast_15minutely("24.94,60.17")
    assert seen_requests[0].query["periods"] == "8"
    assert seen_requests[0].query["dataset"] == "standard"


async def test_observation_latest_with_precipitation(server: TestServer) -> None:
    """Test the station's latest precipitation accumulations (prec=1)."""
    async with _client(server, "/prec") as client:
        obs = await client.observation_latest("24.94,60.17", precipitation="latest")
    assert seen_requests[0].query["prec"] == "1"
    assert obs is not None
    assert obs.station == "Helsinki Kaisaniemi"
    assert obs.precipitation == [
        ObservedPrecipitation(period="1h", endtime="2026-11-06T10:00:00+02:00", accum=0)
    ]


async def test_observation_latest_rounding(server: TestServer) -> None:
    """Test unrounded observation values and several accumulation periods."""
    async with _client(server, "/prec-r0") as client:
        obs = await client.observation_latest(
            "24.94,60.17", precipitation="latest", rounding=0
        )
    assert seen_requests[0].query["rounding"] == "0"
    assert obs is not None
    assert obs.temperature == 2.4
    assert obs.wind_speed == 3.5
    assert [item.period for item in obs.precipitation] == ["1h", "24h"]


async def test_observation_latest_hourly_precipitation(server: TestServer) -> None:
    """Test the past day's one-hour accumulations with their type (prec=2)."""
    async with _client(server, "/prec2") as client:
        obs = await client.observation_latest("18.96,69.65", precipitation="hourly")
    assert seen_requests[0].query["prec"] == "2"
    assert obs is not None
    assert obs.station == "Tromso"
    assert obs.precipitation == []
    # The station skipped the hour ending 06:00, so the day has 23 hours.
    assert len(obs.hourly_precipitation) == 23
    assert {item.prectype for item in obs.hourly_precipitation} == {
        "rain",
        "sleet",
        "undefined",
    }
    assert obs.latest_hourly_precipitation == ObservedHourlyPrecipitation(
        endtime="2026-11-06T13:00:00+01:00", accum=0.3, prectype="rain"
    )


def test_observation_station_without_hourly_precipitation() -> None:
    """Test a station with an empty hourly series has no latest hour."""
    stations = _fixture("observation_latest_prec2.json")["observations"]
    langnes = Observation.from_api(stations[2])
    assert langnes.station == "Tromso / Langnes"
    assert langnes.hourly_precipitation == []
    assert langnes.latest_hourly_precipitation is None


def test_latest_hourly_precipitation_does_not_rely_on_order() -> None:
    """Test the latest hour is found by its end time, not its position."""
    stations = _fixture("observation_latest_prec2.json")["observations"]
    data = dict(stations[0], precip1h=list(reversed(stations[0]["precip1h"])))
    latest = Observation.from_api(data).latest_hourly_precipitation
    assert latest is not None
    assert latest.endtime == "2026-11-06T13:00:00+01:00"


async def test_observation_latest_rejects_unknown_precipitation(
    server: TestServer,
) -> None:
    """Test an unknown precipitation option fails before any request."""
    async with _client(server) as client:
        with pytest.raises(ValueError):
            await client.observation_latest("24.94,60.17", precipitation="daily")  # type: ignore[arg-type]
    assert seen_requests == []


def test_observation_station_without_precipitation_values() -> None:
    """Test a station that reports no accumulations gets an empty list."""
    stations = _fixture("observation_latest_prec.json")["observations"]
    harmaja = Observation.from_api(stations[2])
    assert harmaja.station == "Helsinki Harmaja"
    assert harmaja.precipitation == []


async def test_rounding_sent_only_when_given(server: TestServer) -> None:
    """Test rounding=0 reaches the API and its decimals reach the models."""
    async with _client(server, "/r0") as client:
        current = await client.current("24.94,60.17", rounding=0)
        days = await client.forecast_daily(
            "24.94,60.17", periods=2, dataset="full", rounding=0
        )
    assert [request.query["rounding"] for request in seen_requests] == ["0", "0"]
    assert current.feels_like_temp == -0.91
    assert current.wind_speed == 4.53
    assert current.uv_index == 0.2
    assert days[0].max_temp == 5.14
    assert days[0].min_feels_like_temp == -4.34

    seen_requests.clear()
    async with _client(server) as client:
        await client.current("24.94,60.17")
        await client.forecast_hourly("24.94,60.17", rounding=0)
    assert "rounding" not in seen_requests[0].query
    assert seen_requests[1].query["rounding"] == "0"


async def test_forecast_daily_ensemble(server: TestServer) -> None:
    """Test ensemble=True asks for the ensemble percentiles and parses them."""
    async with _client(server, "/ens") as client:
        days = await client.forecast_daily(
            "24.94,60.17", periods=15, dataset="full", ensemble=True
        )
    assert seen_requests[-1].query["ensemble"] == "1"
    assert len(days) == 14
    assert days[0].max_temp_ensemble == {
        "p000": 3.69,
        "p025": 4.02,
        "p050": 4.02,
        "p075": 4.02,
        "p100": 4.36,
    }
    assert days[0].min_temp_ensemble == {
        "p000": -1.28,
        "p025": -0.94,
        "p050": -0.61,
        "p075": -0.44,
        "p100": 0.38,
    }
    assert days[-1].precip_accum_ensemble == {
        "p010": 0,
        "p025": 0.15,
        "p050": 1.74,
        "p075": 5.35,
        "p090": 8.71,
    }

    seen_requests.clear()
    async with _client(server) as client:
        days = await client.forecast_daily("24.94,60.17")
    assert "ensemble" not in seen_requests[0].query
    assert days[0].max_temp_ensemble is None
