"""Scale-free features so the model works for any store's currency and size.
Everything is divided by the store's own recent level (average of the last 28 days)."""
import numpy as np

LEVEL_DAYS = 28
LAGS = [1, 2, 7, 14, 21, 28]
FEATURES = [f'lag{l}' for l in LAGS] + ['roll7', 'trend', 'ly_same_day', 'ly_next_week_growth']
YEAR = 364  # 52 weeks, so the weekday lines up

def make_row(history):
    """history: list/array of past daily revenue (oldest -> newest), at least 28 values.
    Returns (feature_list, level) for predicting the NEXT day."""
    h = np.asarray(history, dtype=float)
    level = h[-LEVEL_DAYS:].mean()
    if level <= 0:
        return None, 0.0
    row = [h[-l] / level for l in LAGS]
    roll7 = h[-7:].mean() / level
    trend = h[-7:].mean() / max(h[-LEVEL_DAYS:-7].mean(), 1e-9)
    row += [roll7, min(trend, 5.0)]
    # Seasonality from last year (missing -> NaN; the model handles stores with < 1 year of history)
    if len(h) >= YEAR + LEVEL_DAYS:
        ly_level = h[-YEAR - LEVEL_DAYS:-YEAR].mean()
        ly_next = h[-YEAR:-YEAR + 7].mean()
        if ly_level > 0:
            row += [h[-YEAR] / ly_level, min(ly_next / ly_level, 5.0)]
        else:
            row += [np.nan, np.nan]
    else:
        row += [np.nan, np.nan]
    return row, level

def forecast(model, history, days):
    """Recursive forecast: predict tomorrow, append it, repeat."""
    h = list(np.asarray(history, dtype=float))
    out = []
    for _ in range(days):
        row, level = make_row(h)
        if row is None:
            pred = 0.0
        else:
            pred = max(float(model.predict(np.array([row]))[0]) * level, 0.0)
        out.append(pred)
        h.append(pred)
    return out
