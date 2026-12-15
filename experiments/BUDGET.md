# GPU budget

Limit: $25 of HF Jobs credit, separate from InferenceLab's. `l4x1` costs $0.80/h, billed per
second of running time. A job's `timeout` caps its cost. Stop and re-plan if the projected total
passes $20.

The full matrix as first drawn is about 130 cells, around 22 L4 hours. That does not fit, so three
seeds run only on the cells behind a headline number. The rest run one seed.

| Job | Timeout | Max cost | Estimate | Billed | Cost |
|---|---|---|---|---|---|

Planned worst case: $0.00. Spent: $0.00.
