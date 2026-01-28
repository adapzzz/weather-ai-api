from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.main import SWISS_CITIES, app


@pytest.fixture
def any_weather_result_days0() -> dict:
    return {
        "source": "openweathermap.current",
        "days": 0,
        "data": {
            "city": "Zurich",
            "date": "2026-01-28T00:00:00+00:00",
            "temperature": 12.3,
            "feels_like": 11.0,
            "conditions": "Partly cloudy",
            "humidity": 55,
            "wind_speed": 4.0,  # m/s
        },
        "raw": {},
    }


@pytest.fixture
def any_weather_result_days1() -> dict:
    return {
        "source": "openweathermap.onecall",
        "days": 1,
        "data": {
            "city": "Zurich",
            "date": "2026-01-29T00:00:00+00:00",
            "temperature": 9.0,
            "feels_like": 8.0,
            "conditions": "Light rain",
            "humidity": 70,
            "wind_speed": 6.0,  # m/s
        },
        "raw": {},
    }


@pytest.fixture
def set_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # OpenWeather service requires OPENWEATHER_API_KEY to be set.
    monkeypatch.setenv("OPENWEATHER_API_KEY", "test-openweather-key")
    # Ensure Gemini key is unset by default (so ai=on uses heuristic unless a test sets it).
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


@pytest.fixture
async def client(set_required_env: None):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_health_endpoint(client: httpx.AsyncClient):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


@pytest.mark.asyncio
@pytest.mark.parametrize("city", sorted(SWISS_CITIES))
async def test_valid_requests_for_all_swiss_cities(
    client: httpx.AsyncClient, city: str, any_weather_result_days0: dict
):
    mocked = dict(any_weather_result_days0)
    mocked["data"] = dict(mocked["data"])
    mocked["data"]["city"] = city

    with patch("app.main.get_weather_data", new=AsyncMock(return_value=mocked)):
        r = await client.get("/weather", params={"city": city})
    assert r.status_code == 200
    data = r.json()
    assert data["city"] == city
    assert "date" in data
    assert isinstance(data["temperature"], (int, float))
    assert isinstance(data["feels_like"], (int, float))
    assert isinstance(data["humidity"], int)
    assert isinstance(data["wind_speed"], (int, float))
    assert data["ai_recommendation"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("city", ["London", "Paris", "Zürich", "New York", ""])
async def test_invalid_city_returns_400(
    client: httpx.AsyncClient, city: str, any_weather_result_days0: dict
):
    # Even though it should fail before fetch, mock to be safe.
    with patch("app.main.get_weather_data", new=AsyncMock(return_value=any_weather_result_days0)):
        r = await client.get("/weather", params={"city": city})
    assert r.status_code == 400
    body = r.json()
    assert "detail" in body
    assert "Allowed cities" in body["detail"]


@pytest.mark.asyncio
@pytest.mark.parametrize("days", [-1, 8, 999])
async def test_days_out_of_range_returns_400(
    client: httpx.AsyncClient, days: int, any_weather_result_days0: dict
):
    with patch("app.main.get_weather_data", new=AsyncMock(return_value=any_weather_result_days0)):
        r = await client.get("/weather", params={"city": "Zurich", "days": days})
    assert r.status_code == 400
    assert r.json()["detail"] == "Parameter 'days' must be between 0 and 7 (inclusive)."


@pytest.mark.asyncio
@pytest.mark.parametrize("days", [0, 1, 7])
async def test_days_in_range_returns_200(
    client: httpx.AsyncClient,
    days: int,
    any_weather_result_days0: dict,
    any_weather_result_days1: dict,
):
    def _fake_weather(*args, **kwargs):
        if int(days) == 0:
            return any_weather_result_days0
        return any_weather_result_days1

    with patch("app.main.get_weather_data", new=AsyncMock(side_effect=_fake_weather)):
        r = await client.get("/weather", params={"city": "Zurich", "days": days})
    assert r.status_code == 200
    data = r.json()
    assert data["city"] == "Zurich"


@pytest.mark.asyncio
async def test_ai_flag_off_does_not_call_gemini(
    client: httpx.AsyncClient, any_weather_result_days0: dict
):
    with patch("app.main.get_weather_data", new=AsyncMock(return_value=any_weather_result_days0)):
        with patch("app.main.get_clothing_recommendation", new=AsyncMock()) as mocked_ai:
            r = await client.get("/weather", params={"city": "Zurich", "ai": "off"})
    assert r.status_code == 200
    assert r.json()["ai_recommendation"] is None
    mocked_ai.assert_not_awaited()


@pytest.mark.asyncio
async def test_ai_flag_on_with_no_key_returns_heuristic(
    client: httpx.AsyncClient, any_weather_result_days0: dict
):
    with patch("app.main.get_weather_data", new=AsyncMock(return_value=any_weather_result_days0)):
        r = await client.get("/weather", params={"city": "Zurich", "ai": "on"})
    assert r.status_code == 200
    rec = r.json()["ai_recommendation"]
    assert isinstance(rec, str)
    assert len(rec) > 0


@pytest.mark.asyncio
async def test_ai_flag_on_with_key_calls_gemini(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, any_weather_result_days0: dict
):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    with patch("app.main.get_weather_data", new=AsyncMock(return_value=any_weather_result_days0)):
        with patch(
            "app.main.get_clothing_recommendation",
            new=AsyncMock(return_value="Bring a jacket and an umbrella."),
        ) as mocked_ai:
            r = await client.get("/weather", params={"city": "Zurich", "ai": "on"})
    assert r.status_code == 200
    assert r.json()["ai_recommendation"] == "Bring a jacket and an umbrella."
    mocked_ai.assert_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("ai", ["ON", "Off", "  on  "])
async def test_ai_flag_accepts_case_and_whitespace(
    client: httpx.AsyncClient, ai: str, any_weather_result_days0: dict
):
    with patch("app.main.get_weather_data", new=AsyncMock(return_value=any_weather_result_days0)):
        r = await client.get("/weather", params={"city": "Zurich", "ai": ai})
    assert r.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("ai", ["true", "false", "yes", "no", "1", "0", "maybe"])
async def test_ai_flag_invalid_returns_400(
    client: httpx.AsyncClient, ai: str, any_weather_result_days0: dict
):
    with patch("app.main.get_weather_data", new=AsyncMock(return_value=any_weather_result_days0)):
        r = await client.get("/weather", params={"city": "Zurich", "ai": ai})
    assert r.status_code == 400
    assert r.json()["detail"] == "Parameter 'ai' must be 'on' or 'off'."


@pytest.mark.asyncio
async def test_upstream_http_error_returns_502(client: httpx.AsyncClient):
    with patch(
        "app.main.get_weather_data",
        new=AsyncMock(side_effect=RuntimeError("boom")),
    ):
        r = await client.get("/weather", params={"city": "Zurich"})
    assert r.status_code == 502
    assert "boom" in r.json()["detail"]

