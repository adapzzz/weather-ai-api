import os
from typing import Annotated, Optional

import httpx
from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.openapi.utils import get_openapi
from pydantic import BaseModel, Field

from app.services.ai_service import get_clothing_recommendation
from app.services.weather_service import WeatherServiceError, get_weather_data


SWISS_CITIES = {
    "Zurich",
    "Geneva",
    "Basel",
    "Bern",
    "Lausanne",
    "Lucerne",
    "Winterthur",
    "St. Gallen",
    "Lugano",
    "Thun",
}


class WeatherResponse(BaseModel):
    city: str
    date: str = Field(..., description="ISO 8601 date/time string")
    temperature: float = Field(..., description="Temperature in Celsius")
    feels_like: float = Field(..., description="Feels-like temperature in Celsius")
    conditions: str
    humidity: int
    wind_speed: float = Field(..., description="Wind speed in kph")
    ai_recommendation: Optional[str] = None


class ErrorResponse(BaseModel):
    detail: str


OPENAPI_TAGS = [
    {
        "name": "Health",
        "description": "Service health and readiness checks.",
    },
    {
        "name": "Weather",
        "description": "Swiss city weather and optional AI clothing recommendations.",
    },
]


app = FastAPI(
    title="Weather API (Switzerland) + AI",
    description=(
        "A beginner-friendly API that returns weather for a fixed list of Swiss cities, "
        "with optional Gemini-powered clothing recommendations.\n\n"
        "Supported cities: Zurich, Geneva, Basel, Bern, Lausanne, Lucerne, Winterthur, "
        "St. Gallen, Lugano, Thun."
    ),
    version="1.1.0",
    contact={
        "name": "Weather API Maintainer",
        "url": "https://github.com/YOUR_GITHUB_USERNAME/YOUR_REPO",
    },
    license_info={
        "name": "MIT",
        "url": "https://opensource.org/licenses/MIT",
    },
    openapi_tags=OPENAPI_TAGS,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _bad_request(detail: str) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": detail})


def custom_openapi():
    """
    Customize the generated OpenAPI schema (what Swagger UI renders).
    """
    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )

    # Small UX tweaks for Swagger UI
    schema.setdefault("info", {})
    schema["info"]["x-logo"] = {
        "url": "https://fastapi.tiangolo.com/img/logo-margin/logo-teal.png",
        "altText": "Weather API",
    }
    schema["info"]["termsOfService"] = "https://opensource.org/licenses/MIT"

    # Provide a predictable server entry (useful when deployed)
    schema["servers"] = [{"url": "/", "description": "Current host"}]

    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi  # type: ignore[assignment]


@app.exception_handler(httpx.HTTPError)
async def httpx_error_handler(_: Request, exc: httpx.HTTPError) -> JSONResponse:
    return JSONResponse(
        status_code=502,
        content={"detail": f"Upstream weather/AI provider error: {str(exc)}"},
    )


@app.exception_handler(WeatherServiceError)
async def weather_service_error_handler(_: Request, exc: WeatherServiceError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.get(
    "/health",
    tags=["Health"],
    summary="Health check",
    response_model=dict,
    responses={
        200: {
            "description": "Service is healthy",
            "content": {"application/json": {"example": {"status": "ok"}}},
        }
    },
)
async def health() -> dict:
    return {"status": "ok"}


def _heuristic_recommendation(
    *, temperature_c: float, conditions: str, humidity: int, wind_kph: float
) -> str:
    parts: list[str] = []

    if temperature_c <= 0:
        parts.append("Dress warmly (freezing temperatures).")
    elif temperature_c <= 10:
        parts.append("Bring a jacket; it’s chilly.")
    elif temperature_c >= 28:
        parts.append("Stay hydrated and use sun protection.")

    cond = conditions.lower()
    if any(w in cond for w in ("rain", "drizzle", "shower")):
        parts.append("Carry an umbrella or rain jacket.")
    if any(w in cond for w in ("snow", "sleet", "blizzard", "ice")):
        parts.append("Wear boots with good traction; watch for icy surfaces.")
    if "fog" in cond or "mist" in cond:
        parts.append("Drive carefully; visibility may be reduced.")

    if humidity >= 85 and temperature_c >= 20:
        parts.append("It may feel muggy; choose breathable clothing.")

    if wind_kph >= 35:
        parts.append("It’s windy; secure loose items and consider a windbreaker.")

    return " ".join(parts) if parts else "Weather looks mild—dress comfortably."


@app.get(
    "/weather",
    tags=["Weather"],
    summary="Get weather for a Swiss city",
    description=(
        "Returns current weather (days=0) or a forecast for up to 7 days ahead. "
        "If `ai=on`, the response includes a short clothing recommendation."
    ),
    response_model=WeatherResponse,
    responses={
        200: {
            "description": "Weather response",
            "content": {
                "application/json": {
                    "example": {
                        "city": "Zurich",
                        "date": "2026-01-28T00:00:00+00:00",
                        "temperature": 12.3,
                        "feels_like": 11.0,
                        "conditions": "Partly cloudy",
                        "humidity": 55,
                        "wind_speed": 14.4,
                        "ai_recommendation": "Pleasant weather. A light sweater or long-sleeve shirt should be comfortable.",
                    }
                }
            },
        },
        400: {
            "model": ErrorResponse,
            "description": "Invalid request parameters",
            "content": {
                "application/json": {
                    "examples": {
                        "invalid_city": {
                            "summary": "Unsupported city",
                            "value": {
                                "detail": "City must be in Switzerland. Allowed cities: Basel, Bern, Geneva, Lausanne, Lucerne, Lugano, St. Gallen, Thun, Winterthur, Zurich."
                            },
                        },
                        "invalid_days": {
                            "summary": "Days out of range",
                            "value": {"detail": "Parameter 'days' must be between 0 and 7 (inclusive)."},
                        },
                        "invalid_ai": {
                            "summary": "Invalid AI flag",
                            "value": {"detail": "Parameter 'ai' must be 'on' or 'off'."},
                        },
                    }
                }
            },
        },
        502: {
            "model": ErrorResponse,
            "description": "Upstream provider error (weather or AI)",
            "content": {"application/json": {"example": {"detail": "OpenWeatherMap request timed out."}}},
        },
    },
)
async def get_weather(
    city: Annotated[str, Query(..., description="Swiss city name")],
    days: Annotated[int, Query(0, description="Days ahead (0-7)")] = 0,
    ai: Annotated[str, Query("off", description="Enable AI recommendation (on/off)")] = "off",
) -> WeatherResponse | JSONResponse:
    city_clean = city.strip()

    if city_clean not in SWISS_CITIES:
        return _bad_request(
            f"City must be in Switzerland. Allowed cities: {', '.join(sorted(SWISS_CITIES))}."
        )

    if days < 0 or days > 7:
        return _bad_request("Parameter 'days' must be between 0 and 7 (inclusive).")

    ai_clean = ai.strip().lower()
    if ai_clean not in {"on", "off"}:
        return _bad_request("Parameter 'ai' must be 'on' or 'off'.")

    weather = await get_weather_data(city_clean, days)
    data = weather.get("data") or {}
    date_iso = str(data.get("date") or "")
    temperature_c = float(data.get("temperature") or 0.0)
    feels_like_c = float(data.get("feels_like") or temperature_c)
    cond = str(data.get("conditions") or "Unknown")
    humidity = int(data.get("humidity") or 0)
    # OpenWeather returns m/s; present km/h in API response.
    wind_kph = float(data.get("wind_speed") or 0.0) * 3.6

    recommendation: Optional[str] = None
    if ai_clean == "on":
        # Prefer the dedicated AI service (Gemini + fallback)
        recommendation = await get_clothing_recommendation(weather)

    return WeatherResponse(
        city=city_clean,
        date=date_iso,
        temperature=temperature_c,
        feels_like=feels_like_c,
        conditions=cond,
        humidity=humidity,
        wind_speed=wind_kph,
        ai_recommendation=recommendation,
    )

