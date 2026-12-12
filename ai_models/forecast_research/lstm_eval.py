import sys, os, json, warnings; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'; warnings.filterwarnings('ignore')
import numpy as np, pandas as pd, tensorflow as tf
tf.random.set_seed(42); np.random.seed(42)
daily = pd.read_pickle('daily.pkl'); y = daily.values; dates = daily.index
W, H = 28, 7; t0 = int(np.where(dates == pd.Timestamp('2011-08-01'))[0][0])
def window(t):  # last 28 days scaled by their own average -> predict next 7 days (scaled the same way)
    hist = y[t - W:t]; level = hist.mean()
    return hist / level, level
X, Y = [], []
for t in range(W, t0 - H + 1):
    x, lv = window(t)
    if lv <= 0: continue
    X.append(x); Y.append(y[t:t + H] / lv)
X = np.array(X)[..., None]; Y = np.array(Y)
model = tf.keras.Sequential([tf.keras.Input((W, 1)), tf.keras.layers.LSTM(32), tf.keras.layers.Dropout(0.2),
                             tf.keras.layers.Dense(16, activation='relu'), tf.keras.layers.Dense(H)])
model.compile(optimizer=tf.keras.optimizers.Adam(1e-3), loss='mae')
cb = tf.keras.callbacks.EarlyStopping(patience=25, restore_best_weights=True)
hist = model.fit(X, Y, epochs=400, batch_size=32, validation_split=0.15, shuffle=False, callbacks=[cb], verbose=0)
actual = np.load('actual.npy'); origins = np.load('origins.npy')
P = []
for o in origins:
    x, lv = window(o); P.append(np.maximum(model.predict(x[None, :, None], verbose=0)[0] * lv, 0))
P = np.array(P); np.save('pred_LSTM.npy', P)
err = np.abs(P - actual)
r = {'daily_MAE_GBP': round(float(err.mean())), 'daily_WAPE_%': round(float(err.sum() / actual.sum() * 100), 1),
     'weekly_total_error_%': round(float(np.abs(P.sum(1) - actual.sum(1)).sum() / actual.sum() * 100), 1),
     'epochs': len(hist.history['loss']), 'train_windows': len(X), 'params': model.count_params()}
print(json.dumps(r, indent=1)); json.dump(r, open('results_lstm.json', 'w'))
model.save('lstm_forecaster.keras')
