from django.core.management.base import BaseCommand
from django.core.exceptions import ValidationError
import requests
from analytics.models import SessionEvent
from analytics.serializers import SessionEventCreateSerializer
from campaigns.models import AdCampaign
from django.utils.dateparse import parse_datetime

class Command(BaseCommand):
    def handle(self, *args, **kwargs):
        url = 'https://menze-store-backend-1.onrender.com/api/orders/sync/'
        response = requests.get(url, timeout=25)
        response.raise_for_status()
        orders = response.json()
        created = 0
        updated = 0
        for order in orders:
            order_id = str(order['order_id'])
            event_data = {
                'session_id': f'order-{order_id}',
                'event_type': 'purchase',
                'order_id': order_id,
                'revenue': order['total'],
                'order_items': order.get('items', []),
            }
            for field in (
                'user_id',
                'customer_id',
                'utm_source',
                'utm_medium',
                'utm_campaign',
            ):
                if order.get(field) is not None:
                    event_data[
                        'user_id' if field == 'customer_id' else field
                    ] = order[field]
            campaign_id = order.get('campaign_id')
            ad_campaign = order.get('ad_campaign')
            if ad_campaign:
                event_data['ad_campaign'] = ad_campaign
            elif campaign_id:
                try:
                    AdCampaign.objects.get(pk=campaign_id)
                    event_data['ad_campaign'] = campaign_id
                except (
                    AdCampaign.DoesNotExist,
                    ValueError,
                    ValidationError,
                ):
                    event_data['campaign_id'] = campaign_id
            occurred_at = parse_datetime(order.get('created_at', ''))
            if occurred_at is not None:
                event_data['occurred_at'] = occurred_at
            existing = SessionEvent.objects.filter(
                order_id=order_id,
                event_type__in=['purchase', 'checkout_complete'],
            ).first()
            serializer = SessionEventCreateSerializer(
                data=event_data,
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            if existing is None:
                created += 1
            else:
                updated += 1
        self.stdout.write(
            f'Synced {len(orders)} orders: '
            f'{created} created, {updated} updated'
        )