from django.core.management.base import BaseCommand

from apps.ingestion.services import sync_news


class Command(BaseCommand):
    help = 'Fetch and auto-publish latest news from configured RSS feeds and News APIs.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--provider',
            default='all',
            choices=['all', 'rss', 'newsdata', 'gnews'],
            help='News source provider to sync (default: all).',
        )

    def handle(self, *args, **options):
        provider = options['provider']
        self.stdout.write(f'Running Bharat News sync ({provider})...')
        log = sync_news(provider)
        self.stdout.write(
            self.style.SUCCESS(
                f'Status={log.status} | fetched={log.fetched_count} | '
                f'inserted={log.inserted_count} | skipped={log.skipped_duplicates}'
            )
        )
        if log.error_message:
            self.stderr.write(self.style.WARNING(f'Warnings/Errors:\n{log.error_message}'))
