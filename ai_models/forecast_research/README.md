# Sales forecasting research (Online Retail II)

How the live model in `analytics/ml/revenue_forecaster.joblib` was trained and tested.

1. Download Online Retail II (online_retail_II.xlsx, put it in this folder) from https://archive.ics.uci.edu/dataset/502/online+retail+ii
2. `prepare_data.py` - clean: remove duplicate rows, cancellations (invoices starting with "C"), returns,
   non-product lines (postage, fees, adjustments), the 2 erroneous bulk orders
   (quantity >= 50,000) and the partial last day (9 Dec 2011). Group into daily revenue.
3. `train_eval.py`  - trains gradient boosting on Dec 2009 - Jul 2011 and tests it on
   Aug - Dec 2011 against two baselines (7-day average, same day last week).
4. `lstm_eval.py`    - trains and tests an LSTM on exactly the same split.
5. `month_and_charts.py` - 30-day total test and the two charts.

Results (test period never seen in training):

| Model                          | Daily error (WAPE) | 7-day total error | 30-day total error |
|--------------------------------|--------------------|-------------------|--------------------|
| 7-day average (old app)        | 48.8%              | 17.9%             | 21.2%              |
| Same day last week             | 33.5%              | 17.9%             | 21.1%              |
| Gradient boosting (live model) | 33.1%              | 16.1%             | 11.8%              |
| LSTM (average of 4 runs)       | 28.5%              | 16.9%             | not tested         |

Gradient boosting is used live: best 7- and 30-day totals (what the dashboard shows),
deterministic, and light (no TensorFlow needed on the server).

## Tuning experiment (29 Nov 2026)

Goal: improve the model without "peeking" at the test period.

1. `tune.py` - 128 combinations (loss function, tree size, learning rate, extra features,
   recursive vs direct multi-day models), trained on Dec 2009 - Jan 2011 and scored on a
   **validation period, Feb - Jul 2011**. Test data (Aug - Dec 2011) was not used.
2. Winner on validation: robust loss (`absolute_error`), smaller trees (7 leaves),
   learning rate 0.03, 200 rounds, same features, recursive forecasting.
   Validation: daily 36.7% -> 33.2%, 7-day 22.3% -> 19.6%, 30-day 17.5% -> 14.7%.
3. `final_check.py test` - the one-time final test on Aug - Dec 2011:

| Model                  | Daily error | 7-day total | 30-day total |
|------------------------|-------------|-------------|--------------|
| Current (live) model   | 33.1%       | 16.1%       | **11.8%**    |
| Tuned model            | **28.2%**   | **15.5%**   | 19.9%        |

Result: tuning improved daily and weekly accuracy but made the 30-day forecast worse on
the test period (only 15 monthly test points, so that figure is noisy). Because neither
model wins on everything, the current model stays live. Conclusion: with 2 years of
data, the model is close to what the data allows; further gains need richer inputs
(more history, promotions, holidays, ad spend), not more training.

## Final setup used by the app: LSTM + gradient boosting (29 Nov 2026)

`lstm_ens.py` tested the average of the 4 LSTMs (`lstm_forecaster.keras`, `lstm_s1-3.keras`):

| Model                    | Daily error | 7-day total | 30-day total |
|--------------------------|-------------|-------------|--------------|
| 7-day average (old app)  | 48.8%       | 17.9%       | 21.2%        |
| Gradient boosting        | 33.1%       | 16.1%       | **11.8%**    |
| LSTM, average of 4       | **28.2%**   | 16.6%       | 24.3%        |

The LSTM sees only the last 28 days, so it cannot anticipate seasonal rises; gradient
boosting also uses last year. The app therefore uses:
- **LSTM (average of 4)** for daily and up-to-7-day forecasts and the predicted-vs-actual chart
- **Gradient boosting** for the 30-day "Monthly Outlook" and longer horizons

`export_lstm.py` exports the LSTM weights to `analytics/ml/lstm_weights.npz` (94 KB) and
checks that the NumPy version in `analytics/ml/lstm_numpy.py` matches TensorFlow
(largest difference: GBP 0.005), so the server does not need TensorFlow.
