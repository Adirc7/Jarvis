"""The empathy learner: Thompson sampling over the three modes (docs/TRAINING_EMPATHY.md, milestone M2).

Written with Claude on 6 Dec 2026 at Adhi's request; the guide's answer.

Each mode's chance of good feedback is unknown. With `good` good and `bad` bad so far, what Jarvis
believes about it is Beta(good + 1, bad + 1) (the +1s are the flat Beta(1, 1) start: no feedback yet,
every chance equally likely). To choose, draw one number from each mode's Beta and take the biggest:
a mode with little feedback has a wide Beta and sometimes draws high, so it gets tried; a mode that
is clearly liked draws high nearly every time.
"""

from __future__ import annotations

import random


class ThompsonLearner:
    name = "thompson"

    def choose(self, modes: list[str], counts: dict[str, tuple[float, float]], rng: random.Random) -> str:
        def draw(mode: str) -> float:
            good, bad = counts.get(mode, (0.0, 0.0))        # a mode never tried: no feedback yet
            return rng.betavariate(good + 1, bad + 1)      # one sample from its Beta(good + 1, bad + 1)
        return max(modes, key=draw)                         # the mode with the biggest sample
