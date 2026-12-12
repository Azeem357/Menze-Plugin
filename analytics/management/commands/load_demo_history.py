"""
Load ~17 weeks of realistic DEMO shop activity into the analytics database.

The daily revenue pattern is replayed from the real Online Retail II dataset
(Jul-Oct 2011), scaled to an average of PKR 60,000 per day. Around it, the command
creates visits, product views, carts, checkouts and orders with traffic sources and
repeat customers, so every dashboard KPI and the ML forecast have data to work with.

Usage:
    python manage.py load_demo_history            # add demo data
    python manage.py load_demo_history --clear    # remove demo data only

All demo rows have a session_id starting with "demo_", so they never mix with real data.
"""
import csv
import random
import uuid
from datetime import datetime, time, timedelta
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import timezone

from analytics.models import SessionEvent

CSV_PATH = Path(__file__).resolve().parents[2] / 'ml' / 'demo_daily_revenue.csv'
CONVERSION = 0.03          # 3% of visits end in an order
AVG_ORDER_PKR = 4000
SOURCES = [                # (utm_source, utm_medium, utm_campaign, share of visits)
    ('', '', '', 0.55),
    ('instagram', 'paid_social', 'instagram_winter_2026', 0.20),
    ('facebook', 'paid_social', 'facebook_sale', 0.15),
    ('google', 'cpc', 'google_search', 0.10),
]
DEVICES = [('mobile', 0.65), ('desktop', 0.30), ('tablet', 0.05)]
PRODUCTS = list(range(1, 41))
PRODUCT_WEIGHTS = [1 / (i ** 0.8) for i in PRODUCTS]   # a few best-sellers, a long tail
CUSTOMERS = [str(1000 + i) for i in range(600)]
CUSTOMER_WEIGHTS = [1 / (i ** 0.7) for i in range(1, 601)]  # some customers buy again


def pick(options):
    return random.choices(options, weights=[o[-1] for o in options])[0]


class Command(BaseCommand):
    help = 'Load (or --clear) realistic demo shop history for the dashboard and forecast.'

    def add_arguments(self, parser):
        parser.add_argument('--clear', action='store_true', help='Remove demo data only')
        parser.add_argument('--seed', type=int, default=42)

    def handle(self, *args, **options):
        deleted, _ = SessionEvent.objects.filter(session_id__startswith='demo_').delete()
        if options['clear']:
            self.stdout.write(self.style.SUCCESS(f'Removed {deleted} demo events.'))
            return
        if deleted:
            self.stdout.write(f'Replaced {deleted} existing demo events.')

        random.seed(options['seed'])
        with open(CSV_PATH, newline='') as f:
            days = [int(r['revenue_pkr']) for r in csv.DictReader(f)]

        # Last demo day = yesterday. Trim the source (which ends on a Sunday) so its
        # weekdays still line up with the real calendar.
        yesterday = timezone.localdate() - timedelta(days=1)
        trim = (6 - yesterday.weekday()) % 7
        days = days[:len(days) - trim]
        last_day = yesterday
        first_day = last_day - timedelta(days=len(days) - 1)
        tz = timezone.get_current_timezone()

        events, n_orders, total = [], 0, 0
        for i, revenue in enumerate(days):
            day = first_day + timedelta(days=i)
            orders = max(round(revenue / AVG_ORDER_PKR), 0) if revenue > 0 else 0
            visits = max(int(orders / CONVERSION), 40 if revenue > 0 else 15)
            amounts = [random.lognormvariate(0, 0.5) for _ in range(orders)]
            factor = revenue / sum(amounts) if amounts else 0
            buyers = set(random.sample(range(visits), min(orders, visits)))
            for v in range(visits):
                source, medium, campaign, _ = pick(SOURCES)
                device = pick(DEVICES)[0]
                session = f'demo_{uuid.uuid4().hex[:16]}'
                start = timezone.make_aware(
                    datetime.combine(day, time(random.randint(9, 22), random.randint(0, 59))), tz)
                product = str(random.choices(PRODUCTS, weights=PRODUCT_WEIGHTS)[0])
                common = dict(session_id=session, utm_source=source, utm_medium=medium,
                              utm_campaign=campaign, device_type=device, referrer='')

                def add(event_type, minutes, **extra):
                    events.append(SessionEvent(
                        event_type=event_type, occurred_at=start + timedelta(minutes=minutes),
                        page_url=f'https://menze.vercel.app/demo/{event_type}', **common, **extra))

                add('page_view', 0)
                is_buyer = v in buyers
                if is_buyer or random.random() < 0.55:
                    add('product_view', 1, product_id=product)
                if is_buyer or random.random() < 0.12:
                    add('add_to_cart', 3, product_id=product)
                if is_buyer or random.random() < 0.04:
                    add('checkout_start', 5)
                if is_buyer:
                    n_orders += 1
                    amount = round(amounts.pop() * factor, 2)
                    total += amount
                    add('purchase', 8, order_id=f'DEMO-{n_orders}', revenue=amount,
                        user_id=random.choices(CUSTOMERS, weights=CUSTOMER_WEIGHTS)[0])

        SessionEvent.objects.bulk_create(events, batch_size=2000)
        self.stdout.write(self.style.SUCCESS(
            f'Loaded {len(events):,} demo events ({n_orders:,} orders, PKR {total:,.0f}) '
            f'from {first_day} to {last_day}.\n'
            'Next: POST /api/dashboard/calculate-all/ to rebuild the daily metrics.'))
