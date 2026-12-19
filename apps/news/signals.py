from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.news.models import Article


@receiver(post_delete, sender=Article)
def delete_article_image_on_delete(sender, instance, **kwargs):
    """Remove uploaded cover WebP from storage regardless of delete entry point."""
    if instance.image:
        instance.image.delete(save=False)
