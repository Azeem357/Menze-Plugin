"""Run the trained LSTM forecasters with plain NumPy (no TensorFlow needed on the server).

The 4 LSTMs were trained with Keras on the Online Retail II dataset (see
ai_models/forecast_research/). Their weights were exported to lstm_weights.npz.
Each one reads the last 28 days of revenue (divided by their average) and predicts
the next 7 days; the 4 predictions are averaged.
"""
from pathlib import Path

import numpy as np

WINDOW, HORIZON = 28, 7
WEIGHTS_PATH = Path(__file__).resolve().parent / 'lstm_weights.npz'
_models = None


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def _load():
    global _models
    if _models is None:
        data = np.load(WEIGHTS_PATH)
        count = int(data['count'])
        _models = [[data[f'm{i}_w{j}'] for j in range(7)] for i in range(count)]
    return _models


def _predict_one(weights, x):
    """x: 28 scaled values -> 7 scaled predictions. Keras LSTM gate order: i, f, c, o."""
    kernel, recurrent, bias, w1, b1, w2, b2 = weights
    units = recurrent.shape[0]
    h = np.zeros(units)
    c = np.zeros(units)
    for value in x:
        z = value * kernel[0] + h @ recurrent + bias
        i = _sigmoid(z[:units])
        f = _sigmoid(z[units:2 * units])
        g = np.tanh(z[2 * units:3 * units])
        o = _sigmoid(z[3 * units:])
        c = f * c + i * g
        h = o * np.tanh(c)
    hidden = np.maximum(h @ w1 + b1, 0.0)      # Dense(16, relu)
    return hidden @ w2 + b2                    # Dense(7)


def predict_next_7(history):
    """history: past daily revenue (oldest -> newest, >= 28 days). Returns 7 daily forecasts."""
    x = np.asarray(history[-WINDOW:], dtype=float)
    level = x.mean()
    if level <= 0:
        return [0.0] * HORIZON
    # Each model's forecast is floored at 0 first, then the 4 are averaged (as in testing)
    preds = [np.maximum(_predict_one(w, x / level) * level, 0.0) for w in _load()]
    return [float(v) for v in np.mean(preds, axis=0)]


def forecast(history, days):
    """Forecast any number of days, 7 at a time."""
    h = list(np.asarray(history, dtype=float))
    out = []
    while len(out) < days:
        chunk = predict_next_7(h)
        out += chunk
        h += chunk
    return out[:days]
