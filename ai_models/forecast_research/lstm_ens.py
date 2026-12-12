import os, json, warnings; os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'; warnings.filterwarnings('ignore')
import numpy as np, pandas as pd, tensorflow as tf
daily = pd.read_pickle('daily.pkl'); y = daily.values; dates = daily.index
W, H = 28, 7; t0 = int(np.where(dates == pd.Timestamp('2011-08-01'))[0][0])
models = [tf.keras.models.load_model(f) for f in ['lstm_forecaster.keras', 'lstm_s1.keras', 'lstm_s2.keras', 'lstm_s3.keras']]
def pred7(m, hist):
    x = np.asarray(hist[-W:], float); lv = x.mean()
    if lv <= 0: return np.zeros(H)
    return np.maximum(m.predict((x / lv)[None, :, None], verbose=0)[0] * lv, 0)
def predN(ms, hist, n):
    h = list(hist); out = []
    while len(out) < n:
        p = np.mean([pred7(m, h) for m in ms], axis=0); out += list(p); h += list(p)
    return np.array(out[:n])
res = {}
for name, ms in [('single (seed 42)', models[:1]), ('average of 4 LSTMs', models)]:
    de = da = 0; a7 = []; p7 = []; a30 = []; p30 = []
    for o in range(t0, len(y) - 6):
        p = predN(ms, y[:o], 7); a = y[o:o + 7]
        de += np.abs(p - a).sum(); da += a.sum(); a7.append(a.sum()); p7.append(p.sum())
        if o + 30 <= len(y) and (o - t0) % 7 == 0:
            a30.append(y[o:o + 30].sum()); p30.append(predN(ms, y[:o], 30).sum())
    a7, p7, a30, p30 = map(np.array, (a7, p7, a30, p30))
    res[name] = {'daily': round(de / da * 100, 1), 'week': round(float(np.abs(p7 - a7).sum() / a7.sum() * 100), 1),
                 'month': round(float(np.abs(p30 - a30).sum() / a30.sum() * 100), 1), 'n30': len(a30)}
    print(name, res[name])
json.dump(res, open('results_lstm_ensemble.json', 'w'))
