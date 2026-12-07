import sys, os, json, itertools, warnings; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
daily = pd.read_pickle('daily.pkl'); y = daily.values; dates = daily.index
idx = lambda d: int(np.where(dates == pd.Timestamp(d))[0][0])
LD, YEAR = 28, 364

def feats(h, extra):
    h = np.asarray(h, float); level = h[-LD:].mean()
    if level <= 0: return None, 0.0
    r = [h[-l] / level for l in [1, 2, 7, 14, 21, 28]] + [h[-7:].mean() / level, min(h[-7:].mean() / max(h[-LD:-7].mean(), 1e-9), 5)]
    if len(h) >= YEAR + LD:
        lyl = h[-YEAR - LD:-YEAR].mean()
        r += [h[-YEAR] / lyl, min(h[-YEAR:-YEAR + 7].mean() / lyl, 5)] if lyl > 0 else [np.nan] * 2
    else: r += [np.nan] * 2
    if extra:
        r += [h[-14:].mean() / level, h[-LD:].std() / level]                                 # 2-week level, volatility
        if len(h) >= YEAR + LD:
            lyl = h[-YEAR - LD:-YEAR].mean()
            r += [min(h[-YEAR:-YEAR + 30].mean() / lyl, 5) if lyl > 0 else np.nan,          # last year's next-month growth
                  min(level / lyl, 5) if lyl > 0 else np.nan]                                # this year vs last year
        else: r += [np.nan] * 2
    return r, level

def dataset(t_from, t_to, extra, target):
    X, Y = [], []
    for t in range(max(t_from, LD), t_to):
        r, lv = feats(y[:t], extra)
        if r is None: continue
        if target == 'next': yy = y[t] / lv
        elif target.startswith('h'): k = int(target[1:]); yy = y[t + k - 1] / lv
        elif target == 'sum30': yy = y[t:t + 30].sum() / (30 * lv)
        X.append(r); Y.append(yy)
    return np.array(X), np.array(Y)

def mk(p): return HistGradientBoostingRegressor(random_state=42, **p)

def evaluate(cfg, train_end, test_start, test_end):
    """Fit on days < train_end (targets fully inside), forecast 7-day and 30-day totals for origins in [test_start, test_end)."""
    extra, p, mode = cfg['extra'], cfg['params'], cfg['mode']
    models = {}
    if mode == 'recursive':
        X, Y = dataset(LD, train_end, extra, 'next'); models['next'] = mk(p).fit(X, Y)
    else:
        for k in range(1, 8):
            X, Y = dataset(LD, train_end - k + 1, extra, f'h{k}'); models[k] = mk(p).fit(X, Y)
    X, Y = dataset(LD, train_end - 29, extra, 'sum30'); models['m'] = mk(p).fit(X, Y)
    act7, pr7, d_err, d_act, act30, pr30 = [], [], 0, 0, [], []
    for o in range(test_start, test_end - 6):
        r, lv = feats(y[:o], extra)
        if mode == 'recursive':
            h = list(y[:o]); pred = []
            for _ in range(7):
                rr, l2 = feats(h, extra); v = max(float(models['next'].predict([rr])[0]) * l2, 0) if rr else 0; pred.append(v); h.append(v)
        else:
            pred = [max(float(models[k].predict([r])[0]) * lv, 0) for k in range(1, 8)]
        a = y[o:o + 7]; d_err += np.abs(np.array(pred) - a).sum(); d_act += a.sum(); act7.append(a.sum()); pr7.append(sum(pred))
        if o + 30 <= test_end and (o - test_start) % 7 == 0:
            act30.append(y[o:o + 30].sum()); pr30.append(max(float(models['m'].predict([r])[0]), 0) * 30 * lv)
    act7, pr7, act30, pr30 = map(np.array, (act7, pr7, act30, pr30))
    return {'daily': round(d_err / d_act * 100, 1), 'week': round(np.abs(pr7 - act7).sum() / act7.sum() * 100, 1),
            'month': round(np.abs(pr30 - act30).sum() / act30.sum() * 100, 1) if len(act30) else None}

if __name__ == '__main__':
    tr_end, va_s, va_e = idx('2011-02-01'), idx('2011-02-01'), idx('2011-08-01')   # validation: Feb-Jul 2011
    base = dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=20, l2_regularization=1.0)
    results = []
    grid = [dict(base)]
    for lr, it, leaves, msl, loss in itertools.product([0.03, 0.05], [200, 400], [7, 15], [20, 40], ['squared_error', 'absolute_error']):
        grid.append(dict(max_iter=it, learning_rate=lr, max_leaf_nodes=leaves, min_samples_leaf=msl, l2_regularization=1.0, loss=loss))
    for mode in ['recursive', 'direct']:
        for extra in [False, True]:
            for p in grid:
                cfg = {'mode': mode, 'extra': extra, 'params': p}
                r = evaluate(cfg, tr_end, va_s, va_e)
                results.append({**cfg, **r, 'score': r['week'] + r['month']})
    results.sort(key=lambda r: r['score'])
    json.dump(results, open('tune_results.json', 'w'), default=str)
    cur = [r for r in results if r['mode'] == 'recursive' and not r['extra'] and r['params'] == base][0]
    print('CURRENT model on validation:', {k: cur[k] for k in ['daily', 'week', 'month']})
    for r in results[:8]: print(r['mode'], 'extra' if r['extra'] else 'base', r['params'].get('loss', 'squared_error'), r['params']['learning_rate'], r['params']['max_iter'], r['params']['max_leaf_nodes'], r['params']['min_samples_leaf'], '->', r['daily'], r['week'], r['month'])
