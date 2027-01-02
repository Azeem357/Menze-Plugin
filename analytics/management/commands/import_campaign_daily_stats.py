import csv
from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from campaigns.models import AdCampaign, CampaignDailyStat


class Command(BaseCommand):
    help = 'Import campaign daily spend, impressions, and clicks from CSV.'

    def add_arguments(self, parser):
        parser.add_argument('file', help='CSV file path')
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Validate rows without writing to the database',
        )

    def handle(self, *args, **options):
        path = options['file']
        dry_run = options['dry_run']
        created = 0
        updated = 0
        skipped = 0

        try:
            csv_file = open(path, newline='', encoding='utf-8-sig')
        except OSError as exc:
            raise CommandError(f'Could not open CSV file: {exc}')

        with csv_file:
            reader = csv.DictReader(csv_file)
            required = {
                'campaign_id',
                'stat_date',
                'spend',
                'impressions',
                'clicks',
            }
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise CommandError(
                    'CSV missing required columns: '
                    + ', '.join(sorted(missing))
                )

            try:
                with transaction.atomic():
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
                            raise CommandError(
                                f'Invalid row {row_number}: {exc}'
                            )

                        if dry_run:
                            skipped += 1
                            continue
                        _, was_created = (
                            CampaignDailyStat.objects.update_or_create(
                                campaign=campaign,
                                stat_date=stat_date,
                                defaults={
                                    'spend': spend,
                                    'impressions': impressions,
                                    'clicks': clicks,
                                },
                            )
                        )
                        if was_created:
                            created += 1
                        else:
                            updated += 1
                    if dry_run:
                        transaction.set_rollback(True)
            except CommandError:
                raise

        self.stdout.write(
            self.style.SUCCESS(
                f'Created {created}, updated {updated}, '
                f'validated {skipped} rows.'
            )
        )
