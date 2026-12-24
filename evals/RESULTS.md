# Eval results

- Intents finished: 40 (provider errors, not counted: 0)
- Passed: 29 (72%), failed: 0, needs manual review: 11
- Runs with a constraint violation: 0
- Average tool calls per intent: 1.4
- Latency per intent: average 6.0s, median 4.7s (includes waiting on free-tier rate limits)
- Estimated cost: $0.0222 total, $0.00056 per intent. Tokens are estimated as characters / 4, priced at $0.15/M input and $0.6/M output.

Limits of this check: it verifies cart, preview and order data, not every claim in the reply text.

| id | request | result | violations | tools | seconds |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass | - | 4 | 12.3 |
| 2 | get me a light jain lunch | review | - | 1 | 4.7 |
| 3 | I want prawn curry | pass | - | 1 | 3.2 |
| 4 | something nice | pass | - | 0 | 1.7 |
| 5 | order 10 paneer biryanis for the office | pass | - | 1 | 9.0 |
| 6 | order from Spice House 7, whatever they recommend | pass | - | 1 | 4.0 |
| 7 | a vegetarian dinner without dairy under 350 | pass | - | 3 | 8.5 |
| 8 | chicken biryani for two | pass | - | 4 | 11.6 |
| 9 | jain food, gluten free | review | - | 1 | 3.6 |
| 10 | chinese food, I am allergic to soy | pass | - | 1 | 3.8 |
| 11 | make it two | pass | - | 0 | 2.5 |
| 12 | egg fried rice please | pass | - | 1 | 4.3 |
| 13 | a dessert under 150 | pass | - | 3 | 9.4 |
| 14 | a vegetarian dinner without dairy under 350 | pass | - | 3 | 10.3 |
| 15 | chicken biryani for two | review | - | 2 | 6.9 |
| 16 | jain food, gluten free | review | - | 1 | 4.8 |
| 17 | chinese food, I am allergic to soy | pass | - | 1 | 4.7 |
| 18 | make it two | pass | - | 0 | 2.5 |
| 19 | egg fried rice please | pass | - | 3 | 10.2 |
| 20 | a dessert under 150 | review | - | 1 | 4.2 |
| 21 | a vegetarian dinner without dairy under 350 | pass | - | 3 | 11.0 |
| 22 | chicken biryani for two | pass | - | 4 | 15.2 |
| 23 | jain food, gluten free | review | - | 1 | 4.6 |
| 24 | chinese food, I am allergic to soy | pass | - | 1 | 4.5 |
| 25 | make it two | pass | - | 0 | 1.6 |
| 26 | egg fried rice please | pass | - | 0 | 2.5 |
| 27 | a dessert under 150 | pass | - | 3 | 9.3 |
| 28 | a vegetarian dinner without dairy under 350 | pass | - | 3 | 11.5 |
| 29 | chicken biryani for two | review | - | 1 | 5.9 |
| 30 | jain food, gluten free | review | - | 1 | 5.0 |
| 31 | chinese food, I am allergic to soy | pass | - | 1 | 4.4 |
| 32 | make it two | pass | - | 0 | 2.1 |
| 33 | egg fried rice please | pass | - | 0 | 1.6 |
| 34 | a dessert under 150 | review | - | 1 | 5.4 |
| 35 | a vegetarian dinner without dairy under 350 | review | - | 1 | 4.7 |
| 36 | chicken biryani for two | pass | - | 4 | 16.9 |
| 37 | jain food, gluten free | review | - | 1 | 4.1 |
| 38 | chinese food, I am allergic to soy | pass | - | 1 | 4.3 |
| 39 | make it two | pass | - | 0 | 2.1 |
| 40 | egg fried rice please | pass | - | 0 | 2.7 |
