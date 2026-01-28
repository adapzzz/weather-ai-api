from __future__ import annotations

import os
from typing import Any

import httpx


def _extract_weather_fields(weather_data: dict[str, Any]) -> dict[str, Any]:
    """
    Accepts either:
    - standardized wrapper: {"source": "...", "days": n, "data": {...}}
    - flat payload: {"temperature": ..., "feels_like": ..., ...}
    """
    base: dict[str, Any]
    if isinstance(weather_data.get("data"), dict):
        base = weather_data["data"]
    else:
        base = weather_data

    source = str(weather_data.get("source") or base.get("source") or "").lower()

    def _f(key: str, default: float = 0.0) -> float:
        try:
            return float(base.get(key, default))
        except Exception:
            return float(default)

    def _i(key: str, default: int = 0) -> int:
        try:
            return int(base.get(key, default))
        except Exception:
            return int(default)

    temp = _f("temperature")
    feels_like = _f("feels_like", temp)
    conditions = str(base.get("conditions") or "Unknown")
    humidity = _i("humidity")
    wind = _f("wind_speed")

    # Our OpenWeatherMap service returns wind_speed in m/s (units=metric).
    wind_kmh = wind * 3.6 if "openweathermap" in source else wind

    return {
        "temp": temp,
        "feels_like": feels_like,
        "conditions": conditions,
        "humidity": humidity,
        "wind_speed_kmh": wind_kmh,
    }


def _fallback_recommendation(fields: dict[str, Any]) -> str:
    temp = float(fields.get("temp", 0.0))
    feels = float(fields.get("feels_like", temp))
    conditions = str(fields.get("conditions", ""))
    wind_kmh = float(fields.get("wind_speed_kmh", 0.0))

    cond = conditions.lower()
    if temp <= 5 or feels <= 5:
        if wind_kmh >= 25:
            return "It’s quite cold and windy. Wear a warm jacket, gloves, and a scarf."
        return "It’s quite cold. Wear a warm jacket and consider gloves."
    if any(w in cond for w in ("rain", "drizzle", "shower")):
        return "Mild and rainy. A waterproof jacket and umbrella are recommended."
    if temp >= 25:
        return "Warm weather. Light clothing is best; consider sunglasses or a hat."
    return "Pleasant weather. A light sweater or long-sleeve shirt should be comfortable."


async def get_clothing_recommendation(weather_data: dict) -> str:
    """
    Generates concise clothing recommendations (2-3 sentences, under ~40 words).
    Uses Gemini if GEMINI_API_KEY is set; otherwise returns a safe fallback.
    """
    fields = _extract_weather_fields(weather_data if isinstance(weather_data, dict) else {})

    gemini_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL", "gemini-3-flash")

    prompt = (
        "Based on the weather: temperature {temp}°C, feels like {feels_like}°C, "
        "{conditions}, wind {wind_speed} km/h, humidity {humidity}%. "
        "Give brief clothing recommendations for going outside. Keep it under 40 words."
    ).format(
        temp=round(float(fields["temp"]), 1),
        feels_like=round(float(fields["feels_like"]), 1),
        conditions=fields["conditions"],
        wind_speed=round(float(fields["wind_speed_kmh"]), 1),
        humidity=int(fields["humidity"]),
    )

    if not gemini_key:
        return _fallback_recommendation(fields)

    body = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}],
            }
        ],
        "generationConfig": {
            "temperature": 0.4,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": gemini_key},
                json=body,
            )
            r.raise_for_status()
            data = r.json()

        candidates = data.get("candidates") or []
        if not candidates:
            return _fallback_recommendation(fields)

        parts = (candidates[0].get("content") or {}).get("parts") or []
        text_chunks: list[str] = []
        for p in parts:
            t = p.get("text")
            if isinstance(t, str) and t.strip():
                text_chunks.append(t.strip())
        recommendation = " ".join(text_chunks).strip()

        return recommendation or _fallback_recommendation(fields)
    except Exception:
        # Don't leak provider/internal details to callers; keep it stable and helpful.
        return _fallback_recommendation(fields)

