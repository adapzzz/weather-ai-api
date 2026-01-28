from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

# Support both Pydantic v1 and v2 validator APIs.
try:  # pragma: no cover
    from pydantic import field_validator as _field_validator  # type: ignore

    def _validator(field_name: str):
        return _field_validator(field_name)

except Exception:  # pragma: no cover
    from pydantic import validator as _validator  # type: ignore


class SwissCity(str, Enum):
    Zurich = "Zurich"
    Geneva = "Geneva"
    Basel = "Basel"
    Bern = "Bern"
    Lausanne = "Lausanne"
    Lucerne = "Lucerne"
    Winterthur = "Winterthur"
    StGallen = "St. Gallen"
    Lugano = "Lugano"
    Thun = "Thun"


class AiFlag(str, Enum):
    on = "on"
    off = "off"


class WeatherQuery(BaseModel):
    city: SwissCity
    days: int = Field(0, ge=0, le=7, description="Days ahead (0-7)")
    ai: AiFlag = Field(AiFlag.off, description="Enable AI recommendation (on/off)")

    @_validator("days")
    def validate_days(cls, v):  # type: ignore[no-untyped-def]
        if v < 0 or v > 7:
            raise ValueError("days must be between 0 and 7 (inclusive)")
        return v


class WeatherResponse(BaseModel):
    city: str
    date: str = Field(..., description="ISO 8601 date/time string")
    temperature: float = Field(..., description="Temperature in Celsius")
    feels_like: float = Field(..., description="Feels-like temperature in Celsius")
    conditions: str
    humidity: int
    wind_speed: float
    ai_recommendation: Optional[str] = None


class ErrorResponse(BaseModel):
    detail: str

