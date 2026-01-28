## Weather API (FastAPI + OpenWeatherMap + Gemini)

[![Build Status](https://github.com/YOUR_GITHUB_USERNAME/YOUR_REPO/actions/workflows/deploy.yml/badge.svg)](https://github.com/YOUR_GITHUB_USERNAME/YOUR_REPO/actions/workflows/deploy.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![FastAPI](https://img.shields.io/pypi/v/fastapi?label=fastapi)

A beginner-friendly FastAPI service that returns current weather (or up to 7 days ahead) for a **fixed list of Swiss cities**, with optional **AI clothing recommendations**.

### Features

- **Swiss city validation**: only supports `Zurich`, `Geneva`, `Basel`, `Bern`, `Lausanne`, `Lucerne`, `Winterthur`, `St. Gallen`, `Lugano`, `Thun`
- **Forecast support**: `days=0..7`
- **Optional AI**: `ai=on|off` (Gemini) returns a concise clothing suggestion
- **CORS enabled** for `http://localhost:3000`
- **Health check** at `/health`
- **Swagger UI** at `/docs`
- **15-minute cache + rate limiting** (5 calls/min) in the OpenWeatherMap service module

### Tech stack

- **Python** 3.10+
- **FastAPI** (API framework)
- **Pydantic / pydantic-settings** (models + config)
- **httpx** (async HTTP client)
- **pytest + pytest-asyncio** (tests)
- **ruff** (linting)

## API documentation

### GET `/health`

**Example**

```bash
curl -s http://localhost:8000/health
```

**Response**

```json
{ "status": "ok" }
```

### GET `/weather`

**Query parameters**

- **`city`** (required): one of the supported Swiss cities
- **`days`** (optional): integer \(0–7\), default `0`
- **`ai`** (optional): `on` or `off`, default `off`

**Request examples**

Current weather (no AI):

```bash
curl -s "http://localhost:8000/weather?city=Zurich"
```

3 days ahead with AI:

```bash
curl -s "http://localhost:8000/weather?city=Geneva&days=3&ai=on"
```

**Successful response (example)**

```json
{
  "city": "Zurich",
  "date": "2026-01-28T00:00:00+00:00",
  "temperature": 12.3,
  "feels_like": 11.0,
  "conditions": "Partly cloudy",
  "humidity": 55,
  "wind_speed": 14.4,
  "ai_recommendation": "Pleasant weather. A light sweater or long-sleeve shirt should be comfortable."
}
```

**Error responses**

- Invalid city:

```json
{ "detail": "City must be in Switzerland. Allowed cities: Basel, Bern, Geneva, Lausanne, Lucerne, Lugano, St. Gallen, Thun, Winterthur, Zurich." }
```

- Invalid days:

```json
{ "detail": "Parameter 'days' must be between 0 and 7 (inclusive)." }
```

- Invalid ai flag:

```json
{ "detail": "Parameter 'ai' must be 'on' or 'off'." }
```

## Setup

### Local development

Install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a local `.env` (do not commit it). You can start from `.env.example`.

Run the API:

```bash
uvicorn app.main:app --reload
```

Open Swagger docs at `http://localhost:8000/docs`.

### Environment variables

Set these (locally via `.env`, or in your hosting provider dashboard):

- **`OPENWEATHER_API_KEY`**: required for OpenWeatherMap
- **`GEMINI_API_KEY`**: optional; required only if you want real Gemini responses for `ai=on` (otherwise the API returns a built-in fallback recommendation)
- **`ENVIRONMENT`**: `development|staging|production` (default: `development`)
- **`LOG_LEVEL`**: e.g. `INFO` (default: `INFO`)

### Running tests

```bash
pytest -q
```

### Linting

```bash
ruff check .
```

## Deployment (Render.com)

This repo includes a `render.yaml` with:

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`

In the Render dashboard, set:

- `OPENWEATHER_API_KEY`
- `GEMINI_API_KEY` (optional)

## API limits and rate limiting

- **OpenWeatherMap free tier** is rate-limited; this project enforces **~5 calls/minute** in `app/services/weather_service.py`.
- Responses are **cached for 15 minutes** per `(city, days)` to reduce external calls.

## Future improvements

- Use `app/models.py` models directly in `app/main.py` for tighter request/response typing
- Add structured logging + request IDs
- Add retries with backoff for transient upstream failures
- Add a dedicated `/cities` endpoint
- Add CI coverage reporting

## License

MIT License.

Copyright (c) 2026

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

