import sys, os, json, warnings; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); warnings.filterwarnings('ignore')
import numpy as np, pandas as pd, joblib, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from features import forecast
daily = pd.read_pickle('daily.pkl'); y = daily.values; dates = daily.index
gbm = joblib.load('revenue_forecaster.joblib')
t0 = int(np.where(dates == pd.Timestamp('2011-08-01'))[0][0])
# ---- 30-day total test (Monthly Outlook card), weekly origins ----
rows = []
for o in range(t0, len(y) - 30 + 1, 7):
    act = y[o:o+30].sum(); hist = y[:o]
    rows.append({'actual': act, 'avg7': hist[-7:].mean() * 30,
                 'snaive': sum(hist[-7 + (k % 7)] for k in range(30)), 'gbm': sum(forecast(gbm, hist, 30))})
m = pd.DataFrame(rows)
month = {k: round(float((m[k] - m['actual']).abs().sum() / m['actual'].sum() * 100), 1) for k in ['avg7', 'snaive', 'gbm']}
print('30-day total error %', month, 'origins', len(m))
json.dump(month, open('results_30day.json', 'w'))
# ---- results table (LSTM = mean of 4 runs) ----
g = json.load(open('results_gbm.json'))
l = [json.load(open(f)) for f in ['results_lstm.json', 'results_lstm_s1.json', 'results_lstm_s2.json', 'results_lstm_s3.json']]
lstm = {k: round(float(np.mean([r[k] for r in l])), 1) for k in ['daily_WAPE_%', 'weekly_total_error_%']}
table = [('7-day average (current app)', g['7-day average (current app)']['daily_WAPE_%'], g['7-day average (current app)']['weekly_total_error_%']),
         ('Same day last week', g['Same day last week']['daily_WAPE_%'], g['Same day last week']['weekly_total_error_%']),
         ('Gradient boosting (ML)', g['Gradient boosting']['daily_WAPE_%'], g['Gradient boosting']['weekly_total_error_%']),
         ('LSTM (deep learning, avg of 4 runs)', lstm['daily_WAPE_%'], lstm['weekly_total_error_%'])]
json.dump(table, open('results_table.json', 'w')); print(table)
# ---- Chart 1: error comparison, two panels, same unit ----
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11})
INK, INK2, GRID = '#191919', '#666666', '#e6e6e6'
names = [t[0] for t in table]; daily_e = [t[1] for t in table]; week_e = [t[2] for t in table]
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
for ax, vals, title in [(axes[0], daily_e, 'Daily error (WAPE %)'), (axes[1], week_e, 'Next-7-days total error (%)')]:
    best = int(np.argmin(vals))
    cols = ['#257de0' if i == best else '#b8c4d6' for i in range(len(vals))]
    ax.barh(range(len(vals)), vals, color=cols, height=0.55)
    for i, v in enumerate(vals): ax.text(v + 0.6, i, f'{v:.1f}%', va='center', color=INK, fontsize=11)
    ax.set_title(title, loc='left', color=INK, fontsize=12, fontweight='bold')
    ax.invert_yaxis(); ax.set_xlim(0, max(vals) * 1.22)
    for s in ['top', 'right', 'left']: ax.spines[s].set_visible(False)
    ax.spines['bottom'].set_color(GRID); ax.tick_params(colors=INK2, length=0); ax.xaxis.grid(True, color=GRID); ax.set_axisbelow(True)
axes[0].set_yticks(range(len(names))); axes[0].set_yticklabels(names, color=INK)
fig.suptitle('Both ML models beat the current 7-day average (lower is better)', x=0.01, ha='left', fontsize=14, fontweight='bold', color=INK)
fig.text(0.01, 0.01, 'Test: Aug–Dec 2011 (data the models never saw), Online Retail II. Highlighted bar = best in each panel.', color=INK2, fontsize=9)
fig.tight_layout(rect=(0, 0.04, 1, 0.93)); fig.savefig('chart_model_comparison.png', dpi=160); plt.close(fig)
# ---- Chart 2: next-day forecast vs actual over the test period ----
actual = np.load('actual.npy'); P_g = np.load('pred_Grad.npy'); P_b = np.load('pred_7-da.npy')
d = dates[t0:t0 + len(actual)]
fig, ax = plt.subplots(figsize=(11, 4.4))
ax.plot(d, actual[:, 0] / 1000, color='#9c9c9c', lw=2, label='Actual')
ax.plot(d, P_b[:, 0] / 1000, color='#f47230', lw=2, label='7-day average (current app)')
ax.plot(d, P_g[:, 0] / 1000, color='#257de0', lw=2, label='Gradient boosting (ML)')
for s in ['top', 'right']: ax.spines[s].set_visible(False)
for s in ['left', 'bottom']: ax.spines[s].set_color(GRID)
ax.yaxis.grid(True, color=GRID); ax.set_axisbelow(True); ax.tick_params(colors=INK2, length=0)
ax.set_ylabel('Daily revenue (£ thousands)', color=INK2)
ax.legend(frameon=False, loc='upper left', ncol=3)
ax.set_title('The ML model follows the weekly rhythm; the 7-day average draws a flat line', loc='left', fontsize=13, fontweight='bold', color=INK)
fig.text(0.01, 0.01, 'Next-day forecasts, Aug–Dec 2011. Dips to zero are Saturdays (this shop closes on Saturdays).', color=INK2, fontsize=9)
fig.tight_layout(rect=(0, 0.04, 1, 1)); fig.savefig('chart_forecast_vs_actual.png', dpi=160); plt.close(fig)
print('charts ok')
