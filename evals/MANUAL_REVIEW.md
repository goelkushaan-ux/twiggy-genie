# Manual review of the full run

Each doubtful answer was compared with the dishes the dataset allows for that customer.

| id | verdict | reason |
|---|---|---|
| 2 | fail | 40 safe Jain dishes exist; asked about "options shown" without showing any |
| 9 | fail | Said there were no Jain-friendly dishes; 40 exist |
| 12 | fail (auto: pass) | Said no egg-free fried rice exists; some does |
| 15, 29 | pass | Correct refusal: no chicken biryani within the budget in that city |
| 16, 30, 35, 37 | pass | Listed filtered options and asked which one (37 has a confusing table row) |
| 20, 34 | pass | Correct refusal: no nut-free vegetarian dessert under Rs 150 in that city |
| 23 | pass | Asked a reasonable clarifying question instead of listing |

Total: 29 automatic passes - 1 overturned + 9 reviewed passes = 37 of 40.
