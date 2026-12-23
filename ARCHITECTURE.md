# Architecture

    Web app (Next.js, Vercel)          Outside MCP clients
          | /api/chat (SSE)                  | /mcp (bearer token)
    Genie agent ------ same MCP tools ------ MCP server
          \                                  /        REST API
           +---------- services: search, cart, policy, orders
                                  |
                             PostgreSQL

There is one copy of every rule, in `backend/app/services`. REST, MCP and Genie all call it.

## Data

- `restaurants` 1-to-many `dishes` (seeded from the dataset).
- `users` have `api_tokens`, one `cart` with `cart_items`, `confirmations`, `orders`, `chat_sessions`.

## Identity

The bearer token picks the user on the server. No tool takes a user ID. Tokens are random and only their SHA-256 hash is stored; passwords are stored as Argon2 hashes.

## Why confirmation lives in code

A prompt is a request to the model, not a guarantee. `preview_order` stores a random confirmation ID bound to the user, the cart version and a snapshot, with a 10 minute expiry. `place_order` locks that row and rejects a wrong user, expired, used or stale ID, then checks the policies again. Any cart or profile change raises the cart version.

Genie cannot even see `place_order`. Only a whole message that is a clear "yes" to a waiting preview makes application code place the order, with no AI call. "Yes but make it two" is not a yes.

## Duplicate orders and concurrency

Cart and confirmation rows are locked (`SELECT ... FOR UPDATE`), and `orders.confirmation_id` is unique. A retry gets `CONFIRMATION_USED` instead of a second order.

## Prompt injection

Some restaurant descriptions contain instructions. They are never returned by any tool, so the model does not read them. The system prompt also says tool results are data, and every tool call is validated on the server.

## Agent

1. A waiting preview plus "yes" places the order; "no" or any other message cancels it.
2. Otherwise the model calls tools, at most 8 steps per message.
3. It asks one question when the request is ambiguous.
4. If it changes the cart and stops without a preview, the code makes the preview.
5. A budget is only raised to a number the customer typed.

State is kept in `chat_sessions`. Old tool results are dropped to keep calls small. Groq is tried first, then Gemini.

## Order status

Computed from the time since the order was placed (`SIM_SPEED` speeds it up), so no background worker is needed.

## Deployment and trade-offs

- Render free tier with a cron ping to keep it awake; Neon Postgres in the same region; Vercel for the web.
- MCP runs stateless with JSON responses: any instance can answer any request.
- Order status is computed, not stored: simple, but nothing is pushed to the customer.
- CORS allows any origin: requests are authorised by bearer token, not cookies.

## Evaluation

`scripts/run_evals.py` creates a fresh user per intent, drives Genie, answers "yes" where an order is expected, and re-checks dishes against the raw allergen and diet fields. Cases it cannot judge are marked for manual review.
