# GeoJob Matcher

Hitta jobb i ditt område och matcha dem mot ditt CV med AI.

## Arkitektur

```
geojob-matcher/
├── backend/
│   └── app/
│       ├── core/config.py          # Inställningar från .env
│       ├── models/schemas.py       # Pydantic-modeller
│       ├── services/
│       │   ├── company_finder.py   # Hitta företag (mock / Google Places)
│       │   ├── scraper.py          # Skrapa jobbannonssidor
│       │   └── matcher.py          # LLM-matchning CV ↔ annons
│       ├── api/routes.py           # FastAPI endpoints
│       └── main.py
└── frontend/
    └── app.py                      # Streamlit UI
```

## Snabbstart

### 1. Klona och skapa virtuell miljö

```bash
git clone https://github.com/<ditt-användarnamn>/geojob-matcher.git
cd geojob-matcher/backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Konfigurera miljövariabler

```bash
cp .env.example .env
# Öppna .env och fyll i ANTHROPIC_API_KEY (eller OPENAI_API_KEY)
```

### 3. Starta backend

```bash
cd backend
uvicorn app.main:app --reload
# API tillgängligt på http://localhost:8000
# Swagger UI: http://localhost:8000/docs
```

### 4. Starta Streamlit

```bash
# Nytt terminalfönster
cd frontend
pip install -r requirements.txt
streamlit run app.py
# UI tillgängligt på http://localhost:8501
```

## API-endpoints

| Method | Path | Beskrivning |
|--------|------|-------------|
| `POST` | `/api/v1/search` | Fullständigt flöde: hitta → skrapa → matcha |
| `POST` | `/api/v1/scrape` | Skrapa utan AI (debug) |
| `GET`  | `/health` | Hälsokontroll |

## Datakällor för företag

| Källa | Status | Krav |
|-------|--------|------|
| Mock (inbyggd) | ✅ Klar | Inget |
| Google Places API | ✅ Klar | `GOOGLE_PLACES_API_KEY` |

## Teknisk stack

- **Backend:** Python 3.11+, FastAPI, httpx, BeautifulSoup4
- **AI-matchning:** Anthropic Claude eller OpenAI GPT-4o
- **Frontend:** Streamlit
- **Datakällor:** Mock-data / Google Places API
