# AI Itinerary Planner (POC)

A budget-aware travel planning chatbot. Tell it where you want to go and how much you have to spend; it queries real flight, hotel, tour, transfer, restaurant, visa, and package APIs and assembles a complete trip — asking only the questions it actually needs.

**Stack:** Streamlit (UI) + LangGraph + Claude (Anthropic) + FastMCP server + ActivityLinker booking APIs.

---

## What it does

1. User chats: *"I want to go to Dubai with 50k INR for 4 nights, 2 adults"*.
2. Agent extracts slots, asks for any missing piece (one question per turn).
3. Runs a **floor check** — cheapest flight + cheapest hotel + UAE visa. If that exceeds 85% of the budget, the agent surfaces tradeoffs instead of silently overflowing.
4. Searches each component (flights → hotel → tours → transfers → restaurants), presents 3 options per round, deducts cost from the running budget on each selection.
5. Sidebar shows live trip summary, selections, and a debug log of every API call.

---

## Project layout

```
itinerary_planner/
├── app.py                      ← Streamlit entry point
├── config.py                   ← env vars (token, API key, FX rates)
├── requirements.txt
├── .env.example                ← copy to .env and fill in
│
├── agent/
│   ├── graph.py                ← LangGraph ReAct agent
│   ├── state.py                ← TripState definition
│   ├── prompts.py              ← system prompt (budget logic lives here)
│   └── tools.py                ← LangChain tool wrappers
│
├── mcp_server/
│   ├── server.py               ← FastMCP server (exposes tools externally)
│   ├── currency.py             ← AED→INR, formatting
│   ├── dates.py                ← date format helpers
│   └── tools/
│       ├── flights.py
│       ├── hotels.py
│       ├── tours.py
│       ├── transfers.py
│       ├── restaurants.py
│       ├── visa.py
│       └── packages.py
│
├── clients/
│   ├── activitylinker.py       ← HTTP wrapper, retries, headers
│   └── lookups.py              ← city/IATA/country resolution
│
└── data/
    ├── cities.json             ← static lookup table
    └── samples/                ← (empty — populate with API responses for prompt tuning)
```

The MCP tools and the LangChain tools share the same underlying functions in `mcp_server/tools/`. The LangGraph agent calls them in-process for low latency; the FastMCP server (`mcp_server/server.py`) exposes them to any external MCP client (Claude Desktop, n8n, etc.) without code duplication.

---

## Setup

### 1. Install dependencies

```bash
cd itinerary_planner
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and fill in:

- `ANTHROPIC_API_KEY` — from https://console.anthropic.com/
- `ACTIVITYLINKER_TOKEN` — the bearer token from the Postman collection (paste the full JWT, **without** the `Bearer ` prefix)

### 3. Run the UI

```bash
streamlit run app.py
```

Open http://localhost:8501.

---

## Usage

**Option A: Quickstart form (sidebar)**
Pick origin, destination, budget, pax and hit *Start planning* — the agent gets a fully-formed first message.

**Option B: Free chat**
Just type. Try: *"I want to take my family to Dubai next month, around 80k INR for 5 nights, 2 adults + 1 kid age 8"*.

**Behavior to watch for:**
- After a few turns the agent runs a floor check (flights + hotel + visa) in parallel.
- If the floor exceeds 85% of budget, it stops and offers explicit tradeoffs.
- Each selection updates the budget bar in the sidebar.
- The API log expander shows every tool call with its args.

---

## Running the MCP server standalone

The MCP server can also run as a separate process (for external MCP clients):

```bash
python -m mcp_server.server
```

This starts a stdio MCP server. Connect to it from Claude Desktop or any MCP client.

---

## Customization

### Add more destinations

Edit `data/cities.json`. For each new city you need:
- `city_id` — the ActivityLinker city ID (for hotel/restaurant/tour APIs)
- `country_id` — for visa
- `iata` — for flights
- `lat`, `lng` — for transfers

The Postman collection doesn't include a "search cities" endpoint, so you'll need to discover these IDs by inspecting their web app's network calls.

### Tune agent behavior

Edit `agent/prompts.py`. The system prompt controls:
- When to ask vs. search
- Budget allocation percentages
- Hard rules around visa, currency, and tool use

### Add new tools

1. Add a function to `mcp_server/tools/<name>.py` that wraps the API and normalizes the response.
2. Add a `@tool` wrapper in `agent/tools.py` and append it to `ALL_TOOLS`.
3. Add a `@mcp.tool()` wrapper in `mcp_server/server.py` if you want it exposed externally.

---

## Known limitations (POC)

- **Token rotation:** the bearer token is hardcoded in `.env`. In production, refresh it from a login endpoint and cache it.
- **Currency:** FX rates are constants in `config.py`. Use a real FX API in production.
- **City IDs:** only ~13 cities pre-populated. Extend `data/cities.json` for more.
- **No booking step:** the agent searches and presents options but doesn't actually book — selections are tracked in state only. Add booking endpoints when the customer is ready.
- **Hotel response shapes:** the activitylinker API returns slightly different shapes across endpoints; the normalizers in `mcp_server/tools/` try several common key paths but may miss niche fields. Inspect the raw responses in `data/samples/` after first runs and adjust.

---

## Troubleshooting

**"ANTHROPIC_API_KEY is not set"** — copy `.env.example` to `.env` and fill it in.

**"Could not resolve airports for X → Y"** — that city isn't in `data/cities.json`. Add it.

**Empty option lists from a tool** — the API response shape probably differs from what the normalizer expects. Set log level to DEBUG and inspect the raw response, then patch the appropriate `_normalize_*` function.

**Token expired (401)** — generate a fresh JWT from the activitylinker login flow and update `ACTIVITYLINKER_TOKEN` in `.env`.
