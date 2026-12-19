from django.core.management.base import BaseCommand

from apps.news.services import cluster_all_published


class Command(BaseCommand):
    help = 'Cluster related articles across outlets and recompute multi-source trust scores.'

    def handle(self, *args, **options):
        count = cluster_all_published()
        self.stdout.write(self.style.SUCCESS(f'Clustered and scored {count} published articles.'))
