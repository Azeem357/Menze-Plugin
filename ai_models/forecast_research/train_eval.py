import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import os, json, warnings, numpy as np, pandas as pd, joblib
warnings.filterwarnings('ignore')
from sklearn.ensemble import HistGradientBoostingRegressor
from features import make_row, forecast, LEVEL_DAYS, FEATURES
daily = pd.read_pickle('daily.pkl'); y = daily.values; dates = daily.index
TEST_START = pd.Timestamp('2011-08-01'); H = 7
t0 = int(np.where(dates == TEST_START)[0][0])
# ---------- training rows (only days before the test period) ----------
X, Y = [], []
for t in range(LEVEL_DAYS, t0):
    row, level = make_row(y[:t])
    if row is None: continue
    X.append(row); Y.append(y[t] / level)
X, Y = np.array(X), np.array(Y)
gbm = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                    min_samples_leaf=20, l2_regularization=1.0, random_state=42)
gbm.fit(X, Y)
# ---------- walk-forward test: every day in the test period, forecast the next 7 days ----------
origins = range(t0, len(y) - H + 1)
preds = {'7-day average (current app)': [], 'Same day last week': [], 'Gradient boosting': []}
actual = []
for o in origins:
    hist = y[:o]; act = y[o:o+H]; actual.append(act)
    preds['7-day average (current app)'].append(np.repeat(hist[-7:].mean(), H))
    preds['Same day last week'].append(np.array([hist[-7 + (k % 7)] for k in range(H)]))
    preds['Gradient boosting'].append(np.array(forecast(gbm, hist, H)))
actual = np.array(actual)
np.save('actual.npy', actual); np.save('origins.npy', np.array(list(origins)))
res = {}
for name, P in preds.items():
    P = np.array(P); np.save(f'pred_{name[:4]}.npy', P)
    err = np.abs(P - actual)
    wk_p, wk_a = P.sum(1), actual.sum(1)
    res[name] = {'daily_MAE_GBP': round(float(err.mean())),
                 'daily_WAPE_%': round(float(err.sum() / actual.sum() * 100), 1),
                 'weekly_total_error_%': round(float(np.abs(wk_p - wk_a).sum() / wk_a.sum() * 100), 1)}
print(json.dumps(res, indent=1))
print('train rows', len(X), 'test origins', len(actual), 'test period', dates[t0].date(), '->', dates[-1].date())
joblib.dump(gbm, 'revenue_forecaster.joblib')
json.dump(res, open('results_gbm.json', 'w'))
