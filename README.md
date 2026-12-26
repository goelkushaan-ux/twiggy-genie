# Twiggy Genie

An AI food-ordering agent for six Indian cities. The same rules serve a REST API, an MCP server and a chat web app.

- Web app: https://twiggy-genie-ashy.vercel.app/
- API: https://twiggy-genie-3hh1.onrender.com (`/health`, `/docs`)
- MCP endpoint (Streamable HTTP): https://twiggy-genie-3hh1.onrender.com/mcp

Stack: FastAPI, SQLAlchemy, PostgreSQL (Neon), official MCP Python SDK, Groq with Gemini as backup, Next.js.

## Get a test token

    curl -X POST https://twiggy-genie-3hh1.onrender.com/api/eval/token \
      -H "Content-Type: application/json" \
      -d '{"diet":"veg","allergens":["peanut"],"city":"Pune","budget":500}'

Every call creates a new user. Diets: `veg`, `jain`, `eggetarian`, `nonveg`.

## Connect an MCP client

MCP Inspector: run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, enter the `/mcp` URL and add the header `Authorization: Bearer <token>`.

Cursor (`mcp.json`):

    {"mcpServers": {"twiggy": {
      "url": "https://twiggy-genie-3hh1.onrender.com/mcp",
      "headers": {"Authorization": "Bearer <token>"}}}}

Claude.ai connectors expect OAuth, which this server does not implement.

Tested against the live server with MCP Inspector on 26 December 2026.

## Web app

- Explore restaurants, save favourites, manage the cart and place orders.
- Chat with Genie in English or Hinglish.
- Suggestions based on the time of day (IST) and your city's weather, from [Open-Meteo](https://open-meteo.com/).
- Voice input and spoken replies use the browser's speech API (tried in Chrome). Voice only fills the text box; you press Send. The browser vendor may process the audio.
- "Order my usual" repeats the order you place most often, after rechecking diet, allergies and opening status.
- Order status changes are pushed into the chat with server-sent events (the server checks the database every 3 seconds).

## Tools

| Tool | What it does |
|---|---|
| `search_restaurants` | Open restaurants in your city with dishes safe for you; price, rating, ETA, spice filters |
| `get_menu` | Safe dishes of one restaurant |
| `add_to_cart`, `view_cart` | Build and read the cart (one restaurant at a time) |
| `preview_order` | Checks everything and returns a `confirmation_id` (10 minutes, one use) |
| `place_order` | Places the order; needs that `confirmation_id` |
| `track_order`, `cancel_order` | Status; cancel before it is out for delivery |
| `list_orders` | Extra: your own past orders |
| `get_usual` | Extra: the order you place most often, rechecked against diet, allergies and opening status |
| `update_cart_item`, `clear_cart` | Extra: change a quantity, empty the cart |

## Run locally

Backend (from `backend/`):

    pip install -r requirements-dev.txt
    python -m scripts.seed
    uvicorn app.main:app --reload
    python -m pytest -q

`backend/.env` needs `DATABASE_URL`, `GROQ_API_KEY`, `GEMINI_API_KEY`. Optional: `GROQ_MODEL`, `GROQ_FALLBACK_MODELS`, `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`, `LLM_PROVIDERS`, `GROQ_REASONING_EFFORT`, `SIM_SPEED`. Tables are created on startup; there are no migrations.

Web (from `web/`): `npm install`, then `npm run dev`. Set `NEXT_PUBLIC_API_URL` to use another backend.

## Rules the code enforces

- Diet and allergens are checked when searching, adding, previewing and placing. Jain means vegetarian **and** marked Jain-friendly in the data.
- ETA = preparation minutes + straight-line distance in km x 3 minutes.
- Totals above the budget are refused; above ₹2,000 needs a second acknowledgement. The dataset has no delivery fee.
- Restaurant descriptions are never sent to the AI.
- In Genie, an allergy or a vegetarian/Jain request typed in the chat is enforced by code for that chat, on top of the profile.

## Evaluation

Run `python -m scripts.run_evals` from `backend/`. It sends the sample intents through Genie with the real model and writes `evals/RESULTS.md`.

Full run of all 40 intents on 24 December 2026 (`evals/full-run-40.md`):

| Measure | Result |
|---|---|
| Task success after manual review | 37 of 40 (92.5%) |
| Automatic verdict | 29 pass, 0 fail, 11 need review |
| Constraint violations in cart, preview or order | 0 |
| Average tool calls | 1.4 |
| Latency | average 6.0 s, median 4.7 s |
| Estimated model cost | $0.022 total (characters / 4 as tokens, $0.15/M input, $0.60/M output) |

The manual verdicts are in `evals/MANUAL_REVIEW.md`. The three failures (2, 9, 12) were wrong "nothing available" style answers although safe dishes existed.

**One failure and its fix.** In a first run, "lunch" and "dinner" were searched as dish names, so intents 2 and 21 found nothing, and intent 8 added to the cart but skipped the preview. The search now ignores generic meal words and the code makes the preview itself. In the full run 8 and 21 passed. Intent 2 still failed for a second reason: the AI could not see that results were already Jain-filtered. Each result now says so; a separate retest of intents 2, 9 and 12 after that change got all three right. The table above is from before the change.

## Known limitations

- Through MCP, the outside client sends `max_total` and `acknowledge_high_value` itself, so the server cannot prove a human agreed.
- Restaurants are filtered by `is_open`; `open_hours` is not used.
- Login rate limit is in memory (per server instance); tokens expire after 60 days.
- The web app keeps the chat in this browser only; logging out clears it.
- Free AI tiers have small daily limits, so the chat can be unavailable when they run out.
