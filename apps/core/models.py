from django.db import models

from apps.core.utils import validate_hex_color


class SiteSettings(models.Model):
    """Singleton configuration for Bharat News branding, theme colors, and metadata."""

    site_name = models.CharField(max_length=120, default='Bharat News')
    tagline = models.CharField(
        max_length=255,
        default='India • World • Business • Technology • Sports',
    )
    logo = models.ImageField(upload_to='branding/', blank=True, null=True)
    logo_url = models.URLField(max_length=500, blank=True)
    primary_color = models.CharField(
        max_length=7,
        default='#e31e24',
        validators=[validate_hex_color],
    )
    secondary_color = models.CharField(
        max_length=7,
        default='#111827',
        validators=[validate_hex_color],
    )
    meta_description = models.TextField(
        default='Latest breaking news and top stories across India and the world.',
    )
    footer_text = models.TextField(
        default='Independent digital news platform delivering timely stories across India and the world.',
    )
    contact_email = models.EmailField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Site Settings'
        verbose_name_plural = 'Site Settings'

    def __str__(self) -> str:
        return self.site_name

    def save(self, *args, **kwargs):
        self.pk = 1
        self.primary_color = validate_hex_color(self.primary_color)
        self.secondary_color = validate_hex_color(self.secondary_color)
        super().save(*args, **kwargs)

    @classmethod
    def load(cls) -> 'SiteSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def resolved_logo_url(self) -> str:
        if self.logo:
            return self.logo.url
        return self.logo_url
