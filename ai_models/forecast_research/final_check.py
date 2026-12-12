import sys, os, json, warnings; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); warnings.filterwarnings('ignore')
import numpy as np
from tune import y, idx, feats, dataset, mk, LD
OLD = dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=20, l2_regularization=1.0)
NEW = dict(max_iter=200, learning_rate=0.03, max_leaf_nodes=7, min_samples_leaf=20, l2_regularization=1.0, loss='absolute_error')

def run(p, train_end, s, e):
    X, Y = dataset(LD, train_end, False, 'next'); m = mk(p).fit(X, Y)
    X3, Y3 = dataset(LD, train_end - 29, False, 'sum30'); m30 = mk(p).fit(X3, Y3)
    a30, rec30, dir30, de, da, a7, p7 = [], [], [], 0, 0, [], []
    for o in range(s, e - 6):
        h = list(y[:o]); pred = []
        n = 30 if (o + 30 <= e and (o - s) % 7 == 0) else 7
        for _ in range(n):
            r, lv = feats(h, False); v = max(float(m.predict([r])[0]) * lv, 0) if r else 0; pred.append(v); h.append(v)
        a = y[o:o + 7]; de += np.abs(np.array(pred[:7]) - a).sum(); da += a.sum(); a7.append(a.sum()); p7.append(sum(pred[:7]))
        if n == 30:
            r, lv = feats(y[:o], False)
            a30.append(y[o:o + 30].sum()); rec30.append(sum(pred)); dir30.append(max(float(m30.predict([r])[0]), 0) * 30 * lv)
    a7, p7, a30, rec30, dir30 = map(np.array, (a7, p7, a30, rec30, dir30))
    f = lambda p, a: round(float(np.abs(p - a).sum() / a.sum() * 100), 1)
    return {'daily': round(de / da * 100, 1), 'week': f(p7, a7), 'month_sum_of_days': f(rec30, a30), 'month_direct_model': f(dir30, a30), 'n30': len(a30)}

which = sys.argv[1]
if which == 'validation':
    for name, p in [('OLD', OLD), ('NEW', NEW)]:
        print(name, run(p, idx('2011-02-01'), idx('2011-02-01'), idx('2011-08-01')))
else:
    out = {}
    for name, p in [('OLD', OLD), ('NEW', NEW)]:
        out[name] = run(p, idx('2011-08-01'), idx('2011-08-01'), len(y)); print(name, out[name])
    json.dump(out, open('final_test.json', 'w'))
