import logging
from datetime import timedelta
from pathlib import Path

from django.utils import timezone

from .models import SessionEvent


PURCHASE_EVENT_TYPES = ('purchase', 'checkout_complete')
FORECAST_HISTORY_DAYS = 30
FORECAST_WINDOW_DAYS = 7

# ML forecasters, trained and tested on the Online Retail II dataset:
#  - LSTM (average of 4 networks): daily and up to 7-day forecasts (best daily accuracy)
#  - Gradient boosting: 30-day outlook and longer horizons (also uses last year's season)
ML_MODEL_PATH = Path(__file__).resolve().parent / 'ml' / 'revenue_forecaster.joblib'
ML_MIN_HISTORY_DAYS = 35      # needs 28 days for its features + 1 week to start
ML_MAX_HISTORY_DAYS = 392     # 1 year + 4 weeks, for the "last year" features
LSTM_MAX_HORIZON = 7
ML_ACCURACY_NOTE = (
    'Tested on 4 months of unseen data (Online Retail II): daily error 28.2% '
    '(LSTM) and 30-day total error 11.8% (gradient boosting), vs 48.8% and '
    '21.2% for a 7-day average.'
)
logger = logging.getLogger(__name__)
_ml_model = None


def _load_ml_model():
    """Load the trained model once and keep it in memory."""
    global _ml_model
    if _ml_model is None:
        import joblib
        _ml_model = joblib.load(ML_MODEL_PATH)
    return _ml_model


def _daily_revenue(start_date, end_date):
    """Revenue per day from recorded purchases, counting each order once."""
    events = (
        SessionEvent.objects.filter(
            event_type__in=PURCHASE_EVENT_TYPES,
            occurred_at__date__range=(start_date, end_date),
        )
        .order_by('occurred_at', 'id')
        .values('id', 'order_id', 'revenue', 'occurred_at')
        .iterator(chunk_size=1000)
    )
    totals, seen_orders, first_day = {}, set(), None
    for event in events:
        order_key = event['order_id'] or str(event['id'])
        if order_key in seen_orders:
            continue
        seen_orders.add(order_key)
        day = timezone.localtime(event['occurred_at']).date()
        first_day = day if first_day is None else min(first_day, day)
        totals[day] = totals.get(day, 0.0) + float(event['revenue'] or 0)
    return totals, first_day


def _volatility(values):
    mean = sum(values) / len(values) if values else 0
    if not mean:
        return 'low'
    ratio = (sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5 / mean
    return 'high' if ratio >= 0.3 else 'medium' if ratio >= 0.15 else 'low'


def _ml_forecast(horizon_days):
    """Forecast with the trained model, or return None to fall back to the baseline."""
    from .ml import lstm_numpy
    from .ml.features import forecast

    end_date = timezone.localdate() - timedelta(days=1)
    start_date = end_date - timedelta(days=ML_MAX_HISTORY_DAYS - 1)
    totals, first_day = _daily_revenue(start_date, end_date)
    if first_day is None:
        return None
    days = (end_date - first_day).days + 1
    if days < ML_MIN_HISTORY_DAYS:
        return None
    dates = [first_day + timedelta(days=i) for i in range(days)]
    actuals = [round(totals.get(d, 0.0), 2) for d in dates]
    if sum(actuals[-28:]) <= 0:
        return None

    model = _load_ml_model()
    gb_30_days = forecast(model, actuals, max(horizon_days, 30))
    if horizon_days <= LSTM_MAX_HORIZON:
        daily = lstm_numpy.forecast(actuals, horizon_days)   # LSTM: best for the next days
    else:
        daily = gb_30_days[:horizon_days]                    # GB: better for longer periods
    horizon = [round(v, 2) for v in daily]

    # Predicted vs actual for the last 23 days (each made with only the days before it)
    history = []
    for i in range(max(len(dates) - 23, 28), len(dates)):
        predicted = lstm_numpy.predict_next_7(actuals[:i])[0]
        actual = actuals[i]
        history.append({
            'period': dates[i].isoformat(),
            'predicted': round(predicted, 2),
            'actual': actual,
            'variance': (
                round((actual - predicted) / predicted * 100, 2)
                if predicted else None
            ),
        })

    return {
        'model': {
            'status': 'active',
            'title': 'ML Sales Forecast (LSTM + Gradient Boosting)',
            'message': (
                f'Machine-learning forecast from {days} days of your '
                f'recorded sales. {ML_ACCURACY_NOTE}'
            ),
        },
        'note': None,   # no model name shown under the 7-day card
        'daily_average': round(sum(horizon) / len(horizon), 2),
        'daily_forecast': horizon,
        'monthly_value': round(sum(gb_30_days[:30]), 2),
        'volatility': _volatility(actuals[-30:]),
        'history': history,
    }


def build_revenue_forecast(horizon_days=7):
    """Use the ML model when there is enough history; otherwise the 7-day baseline."""
    try:
        result = _ml_forecast(horizon_days)
        if result is not None:
            return result
    except Exception:  # never let the forecast break the page
        logger.exception('ML forecast failed; using the baseline instead')
    return _baseline_forecast(horizon_days)


def _baseline_forecast(horizon_days=7):
    end_date = timezone.localdate() - timedelta(days=1)
    start_date = end_date - timedelta(days=FORECAST_HISTORY_DAYS - 1)
    events = (
        SessionEvent.objects.filter(
            event_type__in=PURCHASE_EVENT_TYPES,
            occurred_at__date__range=(start_date, end_date),
        )
        .order_by('occurred_at', 'id')
        .values('id', 'order_id', 'revenue', 'occurred_at')
        .iterator(chunk_size=1000)
    )

    daily_revenue = {}
    seen_orders = set()
    has_sales = False
    for event in events:
        has_sales = True
        order_key = event['order_id'] or str(event['id'])
        if order_key in seen_orders:
            continue
        seen_orders.add(order_key)
        event_date = timezone.localtime(event['occurred_at']).date()
        daily_revenue[event_date] = (
            daily_revenue.get(event_date, 0.0)
            + float(event['revenue'] or 0)
        )

    dates = [
        start_date + timedelta(days=offset)
        for offset in range(FORECAST_HISTORY_DAYS)
    ]
    actuals = [round(daily_revenue.get(day, 0.0), 2) for day in dates]
    recent_actuals = actuals[-FORECAST_WINDOW_DAYS:]
    daily_average = (
        sum(recent_actuals) / len(recent_actuals)
        if has_sales and recent_actuals
        else None
    )

    history = []
    for index in range(FORECAST_WINDOW_DAYS, len(dates)):
        predicted = sum(
            actuals[index - FORECAST_WINDOW_DAYS:index]
        ) / FORECAST_WINDOW_DAYS
        actual = actuals[index]
        history.append({
            'period': dates[index].isoformat(),
            'predicted': round(predicted, 2),
            'actual': actual,
            'variance': (
                round((actual - predicted) / predicted * 100, 2)
                if predicted else None
            ),
        })

    if daily_average is None:
        return {
            'model': {
                'status': 'offline',
                'title': 'Forecast unavailable',
                'message': (
                    'No completed purchase events were recorded in the '
                    'last 30 days.'
                ),
            },
            'note': None,
            'daily_average': None,
            'daily_forecast': [],
            'monthly_value': None,
            'volatility': None,
            'history': [],
        }

    mean = sum(actuals) / len(actuals)
    variance = sum((value - mean) ** 2 for value in actuals) / len(actuals)
    volatility_ratio = variance ** 0.5 / mean if mean else 0
    volatility = (
        'high' if volatility_ratio >= 0.3
        else 'medium' if volatility_ratio >= 0.15
        else 'low'
    )

    return {
        'model': {
            'status': 'baseline',
            'title': 'Recent Sales Baseline',
            'message': (
                'Uses the average revenue per day over the latest 7 '
                'completed days, based on deduplicated recorded orders. '
                'This is a simple baseline, not a trained ML model.'
            ),
        },
        'note': (
            'Baseline from actual orders in the latest 7 completed '
            'days; not an ML forecast.'
        ),
        'daily_average': round(daily_average, 2),
        'daily_forecast': [
            round(daily_average, 2) for _ in range(horizon_days)
        ],
        'monthly_value': round(daily_average * 30, 2),
        'volatility': volatility,
        'history': history,
    }
