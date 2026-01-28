from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import httpx


OPENWEATHER_CURRENT_URL = "https://api.openweathermap.org/data/2.5/weather"
OPENWEATHER_ONECALL_URL = "https://api.openweathermap.org/data/3.0/onecall"


class WeatherServiceError(RuntimeError):
    """Raised when OpenWeatherMap integration fails."""


@dataclass(frozen=True)
class StandardizedWeather:
    city: str
    date: str  # ISO 8601
    temperature: float  # Celsius
    feels_like: float  # Celsius
    conditions: str
    humidity: int
    wind_speed: float  # m/s from OpenWeather (units=metric)

    def as_dict(self) -> dict[str, Any]:
        return {
            "city": self.city,
            "date": self.date,
            "temperature": self.temperature,
            "feels_like": self.feels_like,
            "conditions": self.conditions,
            "humidity": self.humidity,
            "wind_speed": self.wind_speed,
        }


def get_swiss_city_coordinates() -> dict[str, dict[str, float]]:
    return {
        "Zurich": {"lat": 47.3769, "lon": 8.5417},
        "Geneva": {"lat": 46.2044, "lon": 6.1432},
        "Basel": {"lat": 47.5596, "lon": 7.5886},
        "Bern": {"lat": 46.9480, "lon": 7.4474},
        "Lausanne": {"lat": 46.5197, "lon": 6.6323},
        "Lucerne": {"lat": 47.0502, "lon": 8.3093},
        "Winterthur": {"lat": 47.5000, "lon": 8.7500},
        "St. Gallen": {"lat": 47.4245, "lon": 9.3767},
        "Lugano": {"lat": 46.0037, "lon": 8.9511},
        "Thun": {"lat": 46.7578, "lon": 7.6281},
    }


# ---- Simple async rate limiter (free tier ~5 calls/min) ----
_RATE_LIMIT = 5
_RATE_WINDOW_SECONDS = 60
_rate_lock = asyncio.Lock()
_recent_calls: list[float] = []


async def _acquire_rate_slot() -> None:
    """
    Enforces ~5 calls per minute.
    If limit is exceeded, raises WeatherServiceError with a clear message.
    """
    async with _rate_lock:
        now = time.time()
        cutoff = now - _RATE_WINDOW_SECONDS
        while _recent_calls and _recent_calls[0] < cutoff:
            _recent_calls.pop(0)

        if len(_recent_calls) >= _RATE_LIMIT:
            # Don't sleep (keeps API snappy); let the caller decide how to respond.
            raise WeatherServiceError(
                "Rate limit exceeded (5 calls/min). Please try again in a moment."
            )

        _recent_calls.append(now)


# ---- 15-minute TTL cache (in-memory) ----
_CACHE_TTL_SECONDS = 15 * 60
_cache_lock = asyncio.Lock()
_cache: dict[tuple[str, int], tuple[float, dict[str, Any]]] = {}


def _cache_get(key: tuple[str, int]) -> Optional[dict[str, Any]]:
    entry = _cache.get(key)
    if not entry:
        return None
    ts, value = entry
    if (time.time() - ts) > _CACHE_TTL_SECONDS:
        _cache.pop(key, None)
        return None
    return value


def _cache_set(key: tuple[str, int], value: dict[str, Any]) -> None:
    _cache[key] = (time.time(), value)


def _iso_from_unix(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).replace(microsecond=0).isoformat()


def _require_openweather_key() -> str:
    api_key = os.getenv("OPENWEATHER_API_KEY")
    if not api_key:
        raise WeatherServiceError("Missing required environment variable: OPENWEATHER_API_KEY.")
    return api_key


async def _get_json(client: httpx.AsyncClient, url: str, params: dict[str, Any]) -> dict[str, Any]:
    try:
        await _acquire_rate_slot()
        r = await client.get(url, params=params)
        # OpenWeather uses 429 for rate limiting
        if r.status_code == 429:
            raise WeatherServiceError(
                "OpenWeatherMap rate limit reached (HTTP 429). Please try again later."
            )
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict):
            raise WeatherServiceError("Unexpected OpenWeatherMap response format.")
        return data
    except httpx.TimeoutException as e:
        raise WeatherServiceError("OpenWeatherMap request timed out.") from e
    except httpx.HTTPStatusError as e:
        # Try to surface OpenWeather's message when available
        try:
            payload = e.response.json()
            msg = payload.get("message") if isinstance(payload, dict) else None
        except Exception:
            msg = None
        status = e.response.status_code if e.response is not None else "unknown"
        raise WeatherServiceError(
            f"OpenWeatherMap API error (HTTP {status}).{(' ' + msg) if msg else ''}"
        ) from e
    except httpx.HTTPError as e:
        raise WeatherServiceError("Failed to reach OpenWeatherMap API.") from e


def _standardize_from_current(city: str, payload: dict[str, Any]) -> dict[str, Any]:
    main = payload.get("main") or {}
    wind = payload.get("wind") or {}
    weather_list = payload.get("weather") or []
    conditions = "Unknown"
    if isinstance(weather_list, list) and weather_list:
        w0 = weather_list[0] or {}
        conditions = w0.get("description") or w0.get("main") or "Unknown"

    ts = int(payload.get("dt") or int(time.time()))
    standardized = StandardizedWeather(
        city=city,
        date=_iso_from_unix(ts),
        temperature=float(main.get("temp") or 0.0),
        feels_like=float(main.get("feels_like") or (main.get("temp") or 0.0)),
        conditions=str(conditions),
        humidity=int(main.get("humidity") or 0),
        wind_speed=float(wind.get("speed") or 0.0),
    ).as_dict()

    return {
        "source": "openweathermap.current",
        "days": 0,
        "data": standardized,
        "raw": payload,
    }


def _standardize_from_onecall(city: str, days: int, payload: dict[str, Any]) -> dict[str, Any]:
    daily = payload.get("daily") or []
    if not isinstance(daily, list) or not daily:
        raise WeatherServiceError("OpenWeatherMap One Call response missing 'daily' data.")
    if days < 1 or days > 7:
        raise WeatherServiceError("Parameter 'days' must be between 1 and 7 for forecast.")
    if days >= len(daily):
        raise WeatherServiceError("OpenWeatherMap returned insufficient forecast days.")

    day = daily[days]
    temp = day.get("temp") or {}
    feels = day.get("feels_like") or {}
    weather_list = day.get("weather") or []
    conditions = "Unknown"
    if isinstance(weather_list, list) and weather_list:
        w0 = weather_list[0] or {}
        conditions = w0.get("description") or w0.get("main") or "Unknown"

    ts = int(day.get("dt") or int(time.time()))
    standardized = StandardizedWeather(
        city=city,
        date=_iso_from_unix(ts),
        temperature=float(temp.get("day") or 0.0),
        feels_like=float(feels.get("day") or (temp.get("day") or 0.0)),
        conditions=str(conditions),
        humidity=int(day.get("humidity") or 0),
        wind_speed=float(day.get("wind_speed") or 0.0),
    ).as_dict()

    return {
        "source": "openweathermap.onecall",
        "days": days,
        "data": standardized,
        "raw": payload,
    }


async def get_weather_data(city: str, days: int) -> dict[str, Any]:
    """
    Returns a standardized structure:

    {
      "source": "...",
      "days": <int>,
      "data": {
        "city": str,
        "date": str,
        "temperature": float,
        "feels_like": float,
        "conditions": str,
        "humidity": int,
        "wind_speed": float
      },
      "raw": <provider json>
    }
    """
    city_clean = city.strip()
    cache_key = (city_clean, int(days))

    async with _cache_lock:
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

    api_key = _require_openweather_key()
    coords = get_swiss_city_coordinates().get(city_clean)
    if not coords:
        raise WeatherServiceError(
            f"Unknown Swiss city '{city_clean}'. Use one of: {', '.join(get_swiss_city_coordinates().keys())}."
        )

    if days < 0 or days > 7:
        raise WeatherServiceError("Parameter 'days' must be between 0 and 7 (inclusive).")

    async with httpx.AsyncClient(timeout=15.0) as client:
        if days == 0:
            payload = await _get_json(
                client,
                OPENWEATHER_CURRENT_URL,
                params={
                    "lat": coords["lat"],
                    "lon": coords["lon"],
                    "appid": api_key,
                    "units": "metric",
                },
            )
            result = _standardize_from_current(city_clean, payload)
        else:
            payload = await _get_json(
                client,
                OPENWEATHER_ONECALL_URL,
                params={
                    "lat": coords["lat"],
                    "lon": coords["lon"],
                    "appid": api_key,
                    "units": "metric",
                    "exclude": "minutely,hourly,alerts",
                },
            )
            result = _standardize_from_onecall(city_clean, days, payload)

    async with _cache_lock:
        _cache_set(cache_key, result)

    return result

