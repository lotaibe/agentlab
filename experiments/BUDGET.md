# GPU budget

Limit: $25 of HF Jobs credit, separate from InferenceLab's. `l4x1` costs $0.80/h, billed per
second of running time. A job's `timeout` caps its cost. Stop and re-plan if the projected total
passes $20.

The full matrix as first drawn is about 130 cells, around 22 L4 hours. That does not fit, so three
seeds run only on the cells behind a headline number. The rest run one seed.

| Job | Timeout | Max cost | Estimate | Billed | Cost |
|---|---|---|---|---|---|
| 000_tool_check run 1 | 75m | $1.00 | $0.30 | 1,074 s | $0.24 |
| 000_tool_check run 2 | 60m | $0.80 | $0.25 | 1,318 s | $0.29 |
| 000_tool_check run 3 | 45m | $0.60 | $0.25 | 1,088 s | $0.24 |
| 000_tool_check run 4 | 60m | $0.80 | $0.30 | 1,275 s | $0.28 |
| 000_tool_check run 5 | 45m | $0.60 | $0.25 | 581 s | $0.13 |
| 001_baseline | 60m | $0.80 | $0.50 | 1,649 s | $0.37 |
| 001_baseline run 2 | 75m | $1.00 | $0.45 | 2,171 s | $0.48 |

Planned worst case: $5.60. Spent: $2.03.
