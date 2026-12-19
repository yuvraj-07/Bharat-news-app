from django.core.management.base import BaseCommand
from django.db.models import Q

from apps.core.translator import translate_pending_articles
from apps.news.models import Article


class Command(BaseCommand):
    help = 'Pre-translate published articles into Hindi so Hindi views and briefs load directly from DB cache.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--limit',
            type=int,
            default=250,
            help='Maximum number of uncached published articles to translate (default: 250).',
        )
        parser.add_argument(
            '--with-body',
            action='store_true',
            help='Also pre-translate full HTML bodies (`content_hi`).',
        )

    def handle(self, *args, **options):
        limit = max(1, options['limit'])
        with_body = bool(options['with_body'])

        missing_q = Q(title_hi='') | (Q(brief_summary_hi='') & ~Q(brief_summary=''))
        if with_body:
            missing_q |= Q(content_hi='') & ~Q(content='')

        qs = Article.objects.published().filter(missing_q).order_by('-published_at', '-id')[:limit]
        articles = list(qs)
        if not articles:
            self.stdout.write(self.style.SUCCESS('All published articles already have Hindi cache populated.'))
            return

        self.stdout.write(f'Pre-translating {len(articles)} article(s) to Hindi (with_body={with_body})...')
        updated = 0
        chunk_size = 20
        for idx in range(0, len(articles), chunk_size):
            batch = articles[idx : idx + chunk_size]
            updated += translate_pending_articles(batch, include_body=with_body, max_workers=8)
            self.stdout.write(f'  Processed {min(idx + chunk_size, len(articles))}/{len(articles)} (updated={updated})')

        self.stdout.write(self.style.SUCCESS(f'Done. Hindi cache updated for {updated} article(s).'))
