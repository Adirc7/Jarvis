# Empathy learner on simulated users

Regret after 300 replies, mean ± sd over 100 seeded runs (lower is better); made by `scripts/simulate_empathy.py`.

| user | fixed (balanced) | random | epsilon-greedy (0.1) | thompson |
|---|---|---|---|---|
| wants-logical | 90.0 ± 0.0 | 90.5 ± 4.0 | 13.5 ± 11.7 | 6.9 ± 3.1 |
| wants-supportive | 75.0 ± 0.0 | 79.5 ± 3.6 | 13.8 ± 12.5 | 8.1 ± 4.1 |
| close-call | 0.0 ± 0.0 | 15.0 ± 0.7 | 10.0 ± 8.5 | 10.5 ± 5.3 |
| changes-mind | 82.5 ± 0.0 | 84.7 ± 4.7 | 77.2 ± 9.8 | 63.5 ± 13.6 |
| sparse | 90.0 ± 0.0 | 90.2 ± 3.9 | 23.6 ± 22.9 | 17.8 ± 10.8 |

![regret over time, user who changes their mind](empathy_simulation.svg)
