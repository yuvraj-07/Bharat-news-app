from django.db.backends.signals import connection_created
from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.core.models import SiteSettings


@receiver(connection_created)
def enable_sqlite_wal(sender, connection, **kwargs):
    """Enable WAL mode on SQLite to avoid database-is-locked under concurrent reads/syncs."""
    if connection.vendor == 'sqlite':
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA journal_mode=WAL;')
            cursor.execute('PRAGMA synchronous=NORMAL;')


@receiver(post_delete, sender=SiteSettings)
def delete_site_logo_on_delete(sender, instance, **kwargs):
    if instance.logo:
        instance.logo.delete(save=False)
