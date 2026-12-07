import os, sys, warnings; os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'; warnings.filterwarnings('ignore')
import numpy as np, pandas as pd, tensorflow as tf, importlib.util
files = ['lstm_forecaster.keras', 'lstm_s1.keras', 'lstm_s2.keras', 'lstm_s3.keras']
out = {'count': np.array(len(files))}
models = []
for i, f in enumerate(files):
    m = tf.keras.models.load_model(f); models.append(m)
    lstm, d1, d2 = [l for l in m.layers if l.weights]
    ws = lstm.get_weights() + d1.get_weights() + d2.get_weights()
    for j, w in enumerate(ws): out[f'm{i}_w{j}'] = w.astype(np.float64)
np.savez_compressed(sys.argv[1], **out)
spec = importlib.util.spec_from_file_location('lstm_numpy', sys.argv[2]); ln = importlib.util.module_from_spec(spec); spec.loader.exec_module(ln)
ln.WEIGHTS_PATH = sys.argv[1]
y = pd.read_pickle('daily.pkl').values
maxdiff = 0
for o in range(600, 730, 13):
    x = y[o - 28:o]; lv = x.mean()
    keras_avg = np.mean([np.maximum(m.predict((x / lv)[None, :, None], verbose=0)[0] * lv, 0) for m in models], axis=0)
    np_avg = np.array(ln.predict_next_7(y[:o]))
    maxdiff = max(maxdiff, float(np.max(np.abs(keras_avg - np_avg))))
print('largest difference between TensorFlow and NumPy versions (GBP):', round(maxdiff, 4), '| file KB', os.path.getsize(sys.argv[1]) // 1024)
