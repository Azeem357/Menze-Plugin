import csv
import os
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db.models import Q, Sum
from django.db import transaction
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.parsers import MultiPartParser
from rest_framework.views import APIView
from rest_framework.response import Response
from analytics.models import CustomerAcquisition, SessionEvent
from .models import AdCampaign, CampaignDailyStat
from .serializers import AdCampaignSerializer


PURCHASE_EVENT_TYPES = ['purchase', 'checkout_complete']


def _sum_unique_orders(events):
    seen_orders = set()
    revenue = 0.0
    order_count = 0
    for event in events.only('id', 'order_id', 'revenue'):
        key = event.order_id or str(event.pk)
        if key in seen_orders:
            continue
        seen_orders.add(key)
        order_count += 1
        revenue += float(event.revenue or 0)
    return revenue, order_count


class CampaignListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/campaigns/     → list all campaigns
    POST /api/campaigns/     → create new campaign
    One view handles both
    """
    queryset = AdCampaign.objects.all()
    serializer_class = AdCampaignSerializer
    
    def get_queryset(self):
        queryset = AdCampaign.objects.all()
        
        # Filter by platform
        platform = self.request.query_params.get(
            'platform'
        )
        if platform:
            queryset = queryset.filter(
                platform=platform
            )
        
        # Filter active only
        active = self.request.query_params.get('active')
        if active == 'true':
            queryset = queryset.filter(is_active=True)
        
        return queryset.order_by('-created_at')


class CampaignDetailView(
    generics.RetrieveUpdateDestroyAPIView
):
    """
    GET    /api/campaigns/<id>/ → get one campaign
    PUT    /api/campaigns/<id>/ → update campaign
    DELETE /api/campaigns/<id>/ → delete campaign
    One view handles all three
    """
    queryset = AdCampaign.objects.all()
    serializer_class = AdCampaignSerializer


class CampaignUpdateSpendView(APIView):
    """
    POST /api/campaigns/<id>/update-spend/
    Records current-day campaign delivery totals.
    """
    def post(self, request, pk):
        try:
            campaign = AdCampaign.objects.get(pk=pk)
        except AdCampaign.DoesNotExist:
            return Response(
                {'error': 'Campaign not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        campaign.spend = request.data.get(
            'spend', campaign.spend
        )
        campaign.impressions = request.data.get(
            'impressions', campaign.impressions
        )
        campaign.clicks = request.data.get(
            'clicks', campaign.clicks
        )
        campaign.save()
        CampaignDailyStat.objects.update_or_create(
            campaign=campaign,
            stat_date=timezone.localdate(),
            defaults={
                'spend': campaign.spend,
                'impressions': campaign.impressions,
                'clicks': campaign.clicks,
            },
        )
        
        return Response({
            'success': True,
            'campaign': AdCampaignSerializer(
                campaign
            ).data
        })


class CampaignPerformanceView(APIView):
    def get(self, request):
        try:
            days = int(request.query_params.get('days', 30))
        except (TypeError, ValueError):
            return Response(
                {'error': 'days must be an integer from 1 to 3650'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if days < 1 or days > 3650:
            return Response(
                {'error': 'days must be an integer from 1 to 3650'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        end_date = date.today()
        start_date = end_date - timedelta(days=days - 1)
        all_time = (
            request.query_params.get('all_time') == 'true'
            or days >= 3650
        )
        results = []
        for campaign in AdCampaign.objects.all().order_by('campaign_name'):
            daily_stats = campaign.daily_stats.filter(
                stat_date__range=(start_date, end_date)
            )
            has_daily_stats = daily_stats.exists()
            stats = daily_stats.aggregate(
                spend=Sum('spend'),
                impressions=Sum('impressions'),
                clicks=Sum('clicks'),
            )
            if has_daily_stats:
                spend = float(stats['spend'] or 0)
                impressions = stats['impressions'] or 0
                clicks = stats['clicks'] or 0
                data_source = 'daily_stats'
                data_status = 'available'
                warning = None
            elif all_time:
                spend = float(campaign.spend)
                impressions = campaign.impressions
                clicks = campaign.clicks
                data_source = 'legacy_aggregate'
                data_status = 'legacy_only'
                warning = (
                    'No daily stats exist. This is a legacy aggregate, '
                    'not period-specific campaign data.'
                )
            else:
                spend = 0
                impressions = 0
                clicks = 0
                data_source = 'unavailable'
                data_status = 'period_data_unavailable'
                warning = (
                    'No daily campaign stats exist for this period.'
                )
            attributed_events = SessionEvent.objects.filter(
                ad_campaign=campaign,
                event_type__in=PURCHASE_EVENT_TYPES,
                occurred_at__date__range=(start_date, end_date),
            ).order_by('occurred_at')
            revenue, orders = _sum_unique_orders(attributed_events)
            if not has_daily_stats and all_time:
                revenue = float(campaign.revenue_generated)
                orders = 0

            acquisitions = CustomerAcquisition.objects.filter(
                campaign=campaign
            )
            acquired_in_period = acquisitions.filter(
                acquired_at__date__range=(start_date, end_date)
            ).count()
            customer_keys = list(
                acquisitions.values_list('customer_key', flat=True)
            )
            user_ids = [
                key[len('user:'):]
                for key in customer_keys
                if key.startswith('user:')
            ]
            session_ids = [
                key[len('session:'):]
                for key in customer_keys
                if key.startswith('session:')
            ]
            customer_filter = Q(user_id__in=user_ids) | Q(
                session_id__in=session_ids
            )
            lifetime_events = SessionEvent.objects.filter(
                customer_filter,
                event_type__in=PURCHASE_EVENT_TYPES,
            ).order_by('occurred_at')
            lifetime_revenue, _ = _sum_unique_orders(lifetime_events)
            customer_count = len(customer_keys)

            results.append({
                'campaign_id': str(campaign.pk),
                'campaign_name': campaign.campaign_name,
                'platform': campaign.platform,
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
                'spend': round(spend, 2),
                'impressions': impressions,
                'clicks': clicks,
                'click_through_rate': (
                    round(clicks / impressions * 100, 2)
                    if impressions else 0
                ),
                'revenue': round(revenue, 2),
                'orders': orders,
                'roas': round(revenue / spend, 2) if spend else 0,
                'new_customers': acquired_in_period,
                'cac': (
                    round(spend / acquired_in_period, 2)
                    if acquired_in_period else 0
                ),
                'ltv': (
                    round(lifetime_revenue / customer_count, 2)
                    if customer_count else 0
                ),
                'data_source': data_source,
                'data_status': data_status,
                'warning': warning,
                'ranking_eligible': (
                    spend > 0 or revenue > 0 or orders > 0
                ),
            })

        return Response({
            'days': days,
            'campaigns': results,
        })


class CampaignDailyStatImportView(APIView):
    parser_classes = [MultiPartParser]

    def post(self, request):
        import_key = os.environ.get('MENZE_IMPORT_API_KEY')
        if not import_key:
            return Response(
                {'error': 'MENZE_IMPORT_API_KEY is not configured'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        provided_key = request.headers.get('X-Menze-Import-Key', '')
        if provided_key != import_key:
            return Response(
                {'error': 'Invalid import API key'},
                status=status.HTTP_403_FORBIDDEN,
            )

        csv_file = request.FILES.get('file')
        if csv_file is None:
            return Response(
                {'error': 'A CSV file is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        required_columns = {
            'campaign_id',
            'stat_date',
            'spend',
            'impressions',
            'clicks',
        }
        validated_rows = []
        errors = []
        try:
            decoded = csv_file.read().decode('utf-8-sig')
        except UnicodeDecodeError:
            return Response(
                {'error': 'CSV must be UTF-8 encoded'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reader = csv.DictReader(decoded.splitlines())
        missing_columns = required_columns - set(reader.fieldnames or [])
        if missing_columns:
            return Response(
                {
                    'error': 'CSV missing required columns',
                    'missing': sorted(missing_columns),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        for row_number, row in enumerate(reader, start=2):
            try:
                campaign = AdCampaign.objects.get(
                    pk=row['campaign_id'].strip()
                )
                stat_date = date.fromisoformat(
                    row['stat_date'].strip()
                )
                spend = Decimal(row['spend'].strip())
                impressions = int(row['impressions'].strip())
                clicks = int(row['clicks'].strip())
                if (
                    not spend.is_finite()
                    or spend < 0
                    or impressions < 0
                    or clicks < 0
                ):
                    raise ValueError
            except (
                AdCampaign.DoesNotExist,
                ValueError,
                InvalidOperation,
            ) as exc:
                errors.append({
                    'row': row_number,
                    'error': str(exc),
                })
                continue

            validated_rows.append({
                'campaign': campaign,
                'stat_date': stat_date,
                'spend': spend,
                'impressions': impressions,
                'clicks': clicks,
            })

        if errors:
            return Response(
                {
                    'error': 'CSV contains invalid rows',
                    'created': 0,
                    'updated': 0,
                    'validated': 0,
                    'errors': errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        created = 0
        updated = 0
        with transaction.atomic():
            for row in validated_rows:
                _, was_created = CampaignDailyStat.objects.update_or_create(
                    campaign=row['campaign'],
                    stat_date=row['stat_date'],
                    defaults={
                        'spend': row['spend'],
                        'impressions': row['impressions'],
                        'clicks': row['clicks'],
                    },
                )
                if was_created:
                    created += 1
                else:
                    updated += 1

        return Response({
            'success': True,
            'created': created,
            'updated': updated,
            'validated': len(validated_rows),
        })
