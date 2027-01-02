from datetime import date

from django.utils import timezone

from .models import CustomerAcquisition, SessionEvent


PURCHASE_EVENT_TYPES = ('purchase', 'checkout_complete')


def _customer_key(event):
    if event['user_id']:
        return f"user:{event['user_id']}"
    if event['session_id']:
        return f"session:{event['session_id']}"
    return None


def _subtract_months(current_month, number):
    month_index = current_month.year * 12 + current_month.month - 1 - number
    year, month_zero = divmod(month_index, 12)
    return date(year, month_zero + 1, 1)


def build_cohort_report(months=12):
    months = max(1, min(int(months), 60))
    today = timezone.localdate()
    current_month = date(today.year, today.month, 1)
    first_cohort_month = _subtract_months(
        current_month,
        months - 1,
    )

    acquisitions = {
        row['customer_key']: row['acquired_at']
        for row in CustomerAcquisition.objects.values(
            'customer_key',
            'acquired_at',
        )
    }
    purchase_events = (
        SessionEvent.objects.filter(
            event_type__in=PURCHASE_EVENT_TYPES,
        )
        .exclude(user_id__isnull=True, session_id__isnull=True)
        .order_by('occurred_at', 'id')
        .values(
            'id',
            'user_id',
            'session_id',
            'order_id',
            'revenue',
            'occurred_at',
        )
        .iterator(chunk_size=1000)
    )

    customer_purchases = {}
    customer_acquisition_dates = {}
    seen_orders = set()
    for event in purchase_events:
        if event['occurred_at'] is None:
            continue
        customer_key = _customer_key(event)
        if customer_key is None:
            continue
        order_key = event['order_id'] or str(event['id'])
        if order_key in seen_orders:
            continue
        seen_orders.add(order_key)
        occurred_at = timezone.localtime(event['occurred_at'])
        customer_purchases.setdefault(customer_key, []).append({
            'occurred_at': occurred_at,
            'revenue': float(event['revenue'] or 0),
        })
        current = customer_acquisition_dates.get(customer_key)
        if current is None or occurred_at < current:
            customer_acquisition_dates[customer_key] = occurred_at

    for customer_key, acquired_at in acquisitions.items():
        acquired_at = timezone.localtime(acquired_at)
        current = customer_acquisition_dates.get(customer_key)
        if current is None or acquired_at < current:
            customer_acquisition_dates[customer_key] = acquired_at

    cohorts = {}
    for customer_key, acquired_at in customer_acquisition_dates.items():
        cohort_month = date(acquired_at.year, acquired_at.month, 1)
        if cohort_month < first_cohort_month or cohort_month > current_month:
            continue
        cohorts.setdefault(cohort_month, set()).add(customer_key)

    rows = []
    for cohort_month in sorted(cohorts):
        customers = cohorts[cohort_month]
        acquired_customers = len(customers)
        for offset in range(months):
            period_month = date(
                cohort_month.year + (cohort_month.month - 1 + offset) // 12,
                (cohort_month.month - 1 + offset) % 12 + 1,
                1,
            )
            if period_month > current_month:
                continue
            active_customers = set()
            revenue = 0.0
            for customer_key in customers:
                acquisition_date = customer_acquisition_dates[customer_key]
                for purchase in customer_purchases.get(customer_key, []):
                    purchase_date = purchase['occurred_at']
                    if purchase_date < acquisition_date:
                        continue
                    purchase_month = date(
                        purchase_date.year,
                        purchase_date.month,
                        1,
                    )
                    if purchase_month == period_month:
                        active_customers.add(customer_key)
                        revenue += purchase['revenue']
            cumulative_revenue = sum(
                purchase['revenue']
                for customer_key in customers
                for purchase in customer_purchases.get(customer_key, [])
                if purchase['occurred_at'] >= customer_acquisition_dates[customer_key]
                and date(
                    purchase['occurred_at'].year,
                    purchase['occurred_at'].month,
                    1,
                ) <= period_month
            )
            rows.append({
                'cohort_month': cohort_month.strftime('%Y-%m'),
                'period_month': period_month.strftime('%Y-%m'),
                'month_offset': offset,
                'acquired_customers': acquired_customers,
                'active_customers': len(active_customers),
                'retention_rate': round(
                    len(active_customers) / acquired_customers * 100,
                    2,
                ),
                'revenue': round(revenue, 2),
                'cumulative_revenue': round(cumulative_revenue, 2),
                'ltv': round(cumulative_revenue / acquired_customers, 2),
            })

    return {
        'months': months,
        'cohorts': rows,
        'summary': {
            'cohort_count': len(cohorts),
            'acquired_customers': sum(
                len(customers) for customers in cohorts.values()
            ),
            'total_revenue': round(
                sum(row['revenue'] for row in rows),
                2,
            ),
        },
    }
