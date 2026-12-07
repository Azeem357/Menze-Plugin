import json, numpy as np, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11})
INK, INK2, GRID, HI, LO = '#191919', '#666666', '#e6e6e6', '#257de0', '#b8c4d6'
names = ['7-day average (old app)', 'Same day last week', 'Gradient boosting', 'LSTM (average of 4)']
data = {'Daily error': [48.8, 33.5, 33.1, 28.2], 'Next 7 days (total)': [17.9, 17.9, 16.1, 16.6], 'Next 30 days (total)': [21.2, 21.1, 11.8, 24.3]}
used = {'Daily error': 3, 'Next 7 days (total)': 3, 'Next 30 days (total)': 2}   # which model the app uses for each
fig, axes = plt.subplots(1, 3, figsize=(13, 4.3), sharey=True)
for ax, (title, vals) in zip(axes, data.items()):
    cols = [HI if i == used[title] else LO for i in range(4)]
    ax.barh(range(4), vals, color=cols, height=0.55)
    for i, v in enumerate(vals): ax.text(v + 0.6, i, f'{v:.1f}%', va='center', color=INK, fontweight='bold' if i == used[title] else 'normal')
    ax.set_title(title, loc='left', color=INK, fontsize=12, fontweight='bold'); ax.invert_yaxis(); ax.set_xlim(0, max(vals) * 1.28)
    for s in ['top', 'right', 'left']: ax.spines[s].set_visible(False)
    ax.spines['bottom'].set_color(GRID); ax.tick_params(colors=INK2, length=0); ax.xaxis.grid(True, color=GRID); ax.set_axisbelow(True)
axes[0].set_yticks(range(4)); axes[0].set_yticklabels(names, color=INK)
fig.suptitle('Forecast error by model (lower is better) - blue = model the app uses', x=0.01, ha='left', fontsize=14, fontweight='bold', color=INK)
fig.text(0.01, 0.01, 'Test: Aug-Dec 2011, data the models never saw (Online Retail II). The app uses the LSTM for daily and 7-day forecasts and gradient boosting for 30 days.', color=INK2, fontsize=9)
fig.tight_layout(rect=(0, 0.05, 1, 0.92)); fig.savefig('chart_model_comparison.png', dpi=160)
