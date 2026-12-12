"""Features for the ML sales forecaster.

Every value is divided by the store's own recent level (its average daily revenue
over the last 28 days), so the same trained model works for any store size and
currency. It was trained on 2 years of the public Online Retail II dataset.
"""
import numpy as np

LEVEL_DAYS = 28   # "recent level" window
YEAR = 364        # 52 weeks, so the weekday lines up with last year
LAGS = [1, 2, 7, 14, 21, 28]
FEATURES = [f'lag{l}' for l in LAGS] + ['roll7', 'trend', 'ly_same_day', 'ly_next_week_growth']


def make_row(history):
    """history: past daily revenue, oldest -> newest (at least 28 values).
    Returns (features, level) used to predict the NEXT day, or (None, 0) if no recent sales."""
    h = np.asarray(history, dtype=float)
    level = h[-LEVEL_DAYS:].mean()
    if level <= 0:
        return None, 0.0
    row = [h[-l] / level for l in LAGS]                       # same weekday 1-4 weeks ago, yesterday, etc.
    row.append(h[-7:].mean() / level)                         # this week vs the 28-day level
    row.append(min(h[-7:].mean() / max(h[-LEVEL_DAYS:-7].mean(), 1e-9), 5.0))  # short-term trend
    if len(h) >= YEAR + LEVEL_DAYS:                           # seasonality: what happened a year ago
        ly_level = h[-YEAR - LEVEL_DAYS:-YEAR].mean()
        if ly_level > 0:
            row += [h[-YEAR] / ly_level, min(h[-YEAR:-YEAR + 7].mean() / ly_level, 5.0)]
        else:
            row += [np.nan, np.nan]
    else:                                                     # stores with < 1 year of data
        row += [np.nan, np.nan]
    return row, level


def forecast(model, history, days):
    """Recursive forecast: predict tomorrow, add it to the history, repeat."""
    h = list(np.asarray(history, dtype=float))
    out = []
    for _ in range(days):
        row, level = make_row(h)
        pred = 0.0 if row is None else max(float(model.predict(np.array([row]))[0]) * level, 0.0)
        out.append(pred)
        h.append(pred)
    return out
