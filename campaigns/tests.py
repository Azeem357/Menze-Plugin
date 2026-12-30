from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile

from django.test import TestCase
from rest_framework.test import APIClient

from .models import AdCampaign, CampaignDailyStat


class CampaignPerformanceTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.campaign = AdCampaign.objects.create(
            platform='facebook',
            campaign_name='Winter sale',
            utm_source='facebook',
            utm_medium='paid_social',
            utm_campaign='winter-sale',
        )

    def _capture(self, event_type, **data):
        payload = {
            'event_type': event_type,
            'session_id': 'session-1',
            'occurred_at': datetime.combine(
                date.today(),
                time(12),
                tzinfo=timezone.utc,
            ).isoformat(),
            'utm_source': 'facebook',
            'utm_medium': 'paid_social',
            'utm_campaign': 'winter-sale',
            **data,
        }
        return self.client.post(
            '/api/events/capture/',
            data=payload,
            format='json',
        )

    def test_campaign_metrics_use_attributed_orders_and_first_registration(self):
        today = date.today()
        CampaignDailyStat.objects.create(
            campaign=self.campaign,
            stat_date=today,
            spend='100.00',
            impressions=1000,
            clicks=50,
        )
        registration = self._capture(
            'register',
            user_id='customer-1',
        )
        self.assertEqual(registration.status_code, 201)

        old_purchase = self.client.post(
            '/api/events/capture/',
            data={
                'event_type': 'purchase',
                'session_id': 'session-old',
                'user_id': 'customer-1',
                'order_id': 'old-order',
                'revenue': 100,
                'occurred_at': datetime.combine(
                    today - timedelta(days=5),
                    time(12),
                    tzinfo=timezone.utc,
                ).isoformat(),
            },
            format='json',
        )
        self.assertEqual(old_purchase.status_code, 201)

        purchase_data = {
            'event_type': 'purchase',
            'session_id': 'session-1',
            'user_id': 'customer-1',
            'order_id': 'today-order',
            'revenue': 250,
        }
        first_purchase = self._capture(**purchase_data)
        duplicate_purchase = self._capture(**purchase_data)
        self.assertEqual(first_purchase.status_code, 201)
        self.assertEqual(duplicate_purchase.status_code, 201)

        response = self.client.get('/api/campaigns/performance/?days=1')

        self.assertEqual(response.status_code, 200)
        result = response.data['campaigns'][0]
        self.assertEqual(result['spend'], 100.0)
        self.assertEqual(result['revenue'], 250.0)
        self.assertEqual(result['orders'], 1)
        self.assertEqual(result['roas'], 2.5)
        self.assertEqual(result['new_customers'], 1)
        self.assertEqual(result['cac'], 100.0)
        self.assertEqual(result['ltv'], 350.0)
        self.assertEqual(result['click_through_rate'], 5.0)
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.roas, 2.5)
        self.assertEqual(self.campaign.click_through_rate, 5.0)

    def test_unknown_paid_utm_campaign_is_rejected(self):
        response = self.client.post(
            '/api/events/capture/',
            data={
                'event_type': 'page_view',
                'session_id': 'session-unknown',
                'utm_source': 'facebook',
                'utm_campaign': 'not-configured',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('utm_campaign', response.data)

    def test_duplicate_platform_and_utm_campaign_is_rejected_case_insensitively(self):
        response = self.client.post(
            '/api/campaigns/',
            data={
                'platform': 'facebook',
                'campaign_name': 'Duplicate winter sale',
                'utm_source': 'facebook',
                'utm_medium': 'paid_social',
                'utm_campaign': 'WINTER-SALE',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('utm_campaign', response.data)

    def test_same_utm_campaign_is_allowed_for_different_platforms(self):
        response = self.client.post(
            '/api/campaigns/',
            data={
                'platform': 'instagram',
                'campaign_name': 'Winter sale on Instagram',
                'utm_source': 'instagram',
                'utm_medium': 'paid_social',
                'utm_campaign': 'winter-sale',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)

    def test_missing_daily_stats_reports_period_unavailable(self):
        response = self.client.get(
            '/api/campaigns/performance/?days=30'
        )
        self.assertEqual(response.status_code, 200)
        result = response.data['campaigns'][0]
        self.assertEqual(result['data_source'], 'unavailable')
        self.assertEqual(
            result['data_status'],
            'period_data_unavailable',
        )
        self.assertFalse(result['ranking_eligible'])

    def test_all_time_uses_legacy_aggregate_with_warning(self):
        self.campaign.spend = 1200
        self.campaign.revenue_generated = 4800
        self.campaign.impressions = 1000
        self.campaign.clicks = 50
        self.campaign.save()

        response = self.client.get(
            '/api/campaigns/performance/?days=30&all_time=true'
        )

        self.assertEqual(response.status_code, 200)
        result = response.data['campaigns'][0]
        self.assertEqual(result['data_source'], 'legacy_aggregate')
        self.assertEqual(result['data_status'], 'legacy_only')
        self.assertEqual(result['spend'], 1200)
        self.assertEqual(result['revenue'], 4800)
        self.assertEqual(result['roas'], 4)
        self.assertIn('legacy aggregate', result['warning'])

    def test_performance_rejects_invalid_date_range(self):
        response = self.client.get('/api/campaigns/performance/?days=0')

        self.assertEqual(response.status_code, 400)


class CampaignDailyStatImportTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.campaign = AdCampaign.objects.create(
            platform='instagram',
            campaign_name='Winter 2026',
            utm_source='instagram',
            utm_medium='paid_social',
            utm_campaign='winter-2026',
        )

    @patch.dict(
        'os.environ',
        {'MENZE_IMPORT_API_KEY': 'test-import-key'},
    )
    def test_imports_daily_stats_with_api_key(self):
        csv_data = (
            'campaign_id,stat_date,spend,impressions,clicks\n'
            f'{self.campaign.pk},2026-12-01,500,10000,200\n'
        )
        response = self.client.post(
            '/api/campaigns/daily-stats/import/',
            data={
                'file': SimpleUploadedFile(
                    'campaign_daily_stats.csv',
                    csv_data.encode('utf-8'),
                    content_type='text/csv',
                ),
            },
            format='multipart',
            HTTP_X_MENZE_IMPORT_KEY='test-import-key',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['created'], 1)
        stat = CampaignDailyStat.objects.get(
            campaign=self.campaign,
            stat_date=date(2026, 12, 1),
        )
        self.assertEqual(float(stat.spend), 500)
        self.assertEqual(stat.impressions, 10000)
        self.assertEqual(stat.clicks, 200)

    @patch.dict(
        'os.environ',
        {'MENZE_IMPORT_API_KEY': 'test-import-key'},
    )
    def test_rejects_invalid_api_key(self):
        response = self.client.post(
            '/api/campaigns/daily-stats/import/',
            data={
                'file': SimpleUploadedFile(
                    'campaign_daily_stats.csv',
                    b'campaign_id,stat_date,spend,impressions,clicks\n',
                    content_type='text/csv',
                ),
            },
            format='multipart',
            HTTP_X_MENZE_IMPORT_KEY='wrong-key',
        )

        self.assertEqual(response.status_code, 403)

# Create your tests here.
