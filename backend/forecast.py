"""How many blankets each hub is likely to hand over in the next few nights.

A weighted average of the last week, newest days counting most, plus half of the week-on-week change.
Plain arithmetic on purpose: it can be checked by hand, and it reports how far off it has been.
What was handed over is not the same as what was needed. A hub that ran out will look as if it needed less.
"""
NIGHTS = 3
KEEP = 60                                                        # days of history


def predict(history, nights=NIGHTS):
    if len(history) < 7:
        return None                                              # too little to say anything honest
    week = history[-7:]
    level = sum(q * w for w, q in enumerate(week, 1)) / 28
    before = history[-14:-7]
    slope = (sum(week) - sum(before)) / 49 / 2 if len(before) == 7 else 0
    return [max(0, round(level + slope * n)) for n in range(1, nights + 1)]


def off_by(history):
    """Average miss over the last 7 days: (this forecast, simply repeating the day before)."""
    days = range(max(7, len(history) - 7), len(history))
    if not days:
        return None
    return (round(sum(abs(predict(history[:d], 1)[0] - history[d]) for d in days) / len(days), 1),
            round(sum(abs(history[d - 1] - history[d]) for d in days) / len(days), 1))
