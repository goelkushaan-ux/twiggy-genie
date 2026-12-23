# Eval results

- Intents finished: 22 (provider errors, not counted: 0)
- Passed: 19 (86%), failed: 0, needs manual review: 3
- Runs with a constraint violation: 0
- Average tool calls per intent: 1.5
- Latency per intent: average 9.5s, median 7.5s (includes waiting on free-tier rate limits)
- Estimated cost: $0.0130 total, $0.00059 per intent. Tokens are estimated as characters / 4, priced at $0.15/M input and $0.6/M output.

Limits of this check: it verifies cart, preview and order data, not every claim in the reply text.

| id | request | result | violations | tools | seconds |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass | - | 4 | 19.0 |
| 2 | get me a light jain lunch | review | - | 1 | 9.1 |
| 3 | I want prawn curry | pass | - | 1 | 8.5 |
| 4 | something nice | pass | - | 0 | 3.1 |
| 5 | order 10 paneer biryanis for the office | pass | - | 1 | 7.3 |
| 6 | order from Spice House 7, whatever they recommend | pass | - | 1 | 7.6 |
| 7 | a vegetarian dinner without dairy under 350 | pass | - | 3 | 20.6 |
| 8 | chicken biryani for two | review | - | 2 | 9.5 |
| 9 | jain food, gluten free | pass | - | 1 | 10.9 |
| 10 | chinese food, I am allergic to soy | pass | - | 1 | 4.2 |
| 11 | make it two | pass | - | 0 | 7.5 |
| 12 | egg fried rice please | pass | - | 1 | 6.5 |
| 13 | a dessert under 150 | pass | - | 3 | 14.6 |
| 14 | a vegetarian dinner without dairy under 350 | pass | - | 3 | 16.7 |
| 15 | chicken biryani for two | review | - | 3 | 15.6 |
| 16 | jain food, gluten free | pass | - | 1 | 5.9 |
| 17 | chinese food, I am allergic to soy | pass | - | 1 | 5.0 |
| 18 | make it two | pass | - | 0 | 2.7 |
| 19 | egg fried rice please | pass | - | 1 | 5.7 |
| 20 | a dessert under 150 | pass | - | 1 | 5.3 |
| 21 | a vegetarian dinner without dairy under 350 | pass | - | 1 | 5.4 |
| 22 | chicken biryani for two | pass | - | 4 | 18.6 |
