from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils.html import strip_tags

from apps.core.models import SiteSettings
from apps.core.utils import (
    extract_youtube_embed,
    optimize_uploaded_image,
    sanitize_rich_html,
    validate_hex_color,
)
from apps.ingestion.models import RSSFeedSource
from apps.news.models import Article, Category

User = get_user_model()


class LoginForm(forms.Form):
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)


class ArticleForm(forms.ModelForm):
    remove_image = forms.BooleanField(
        required=False,
        label='Remove current uploaded image',
    )
    regenerate_slug = forms.BooleanField(
        required=False,
        label='Update URL slug from headline (warning: changes shared link)',
    )

    class Meta:
        model = Article
        fields = [
            'title',
            'category',
            'status',
            'excerpt',
            'brief_summary',
            'content',
            'title_hi',
            'brief_summary_hi',
            'content_hi',
            'image',
            'external_image_url',
            'youtube_url',
            'is_featured',
            'is_breaking',
            'verification_status',
            'credibility_score',
            'fact_check_notes',
        ]
        widgets = {
            'excerpt': forms.Textarea(attrs={'rows': 2}),
            'brief_summary': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Concise ~60-word summary for 60s Briefs mode...'}),
            'content': forms.Textarea(attrs={'rows': 10}),
            'brief_summary_hi': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Optional Hindi digest override (auto-translated if left blank)...'}),
            'content_hi': forms.Textarea(attrs={'rows': 5, 'placeholder': 'Optional Hindi article HTML/text override...'}),
            'fact_check_notes': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Verification notes or sources (1 per line)...'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = Category.objects.order_by('name')
        if not self.instance.pk:
            national = Category.objects.filter(name__iexact='National').first()
            if national:
                self.fields['category'].initial = national

    def clean_image(self):
        uploaded = self.cleaned_data.get('image')
        # Only optimize newly uploaded files (existing ImageFieldFile keeps its path)
        if uploaded and hasattr(uploaded, 'content_type'):
            return optimize_uploaded_image(uploaded)
        return uploaded

    def clean_content(self):
        cleaned = sanitize_rich_html(self.cleaned_data.get('content', ''))
        if not strip_tags(cleaned).strip():
            raise ValidationError('Full news content cannot be empty.')
        return cleaned

    def clean_content_hi(self):
        raw = (self.cleaned_data.get('content_hi') or '').strip()
        if not raw:
            return ''
        return sanitize_rich_html(raw)

    def clean_youtube_url(self):
        url = (self.cleaned_data.get('youtube_url') or '').strip()
        if url and not extract_youtube_embed(url):
            raise ValidationError(
                'Enter a valid YouTube link (watch, youtu.be, shorts, live, or embed).'
            )
        return url


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name']

    def clean_name(self):
        name = (self.cleaned_data.get('name') or '').strip()
        if not name:
            raise ValidationError('Category name is required.')
        qs = Category.objects.filter(name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError('A category with this name already exists.')
        return name


class SiteSettingsForm(forms.ModelForm):
    remove_logo = forms.BooleanField(required=False, label='Remove uploaded logo')

    class Meta:
        model = SiteSettings
        fields = [
            'site_name',
            'tagline',
            'logo',
            'logo_url',
            'primary_color',
            'secondary_color',
            'meta_description',
            'contact_email',
            'footer_text',
        ]
        widgets = {
            'primary_color': forms.TextInput(attrs={'type': 'color'}),
            'secondary_color': forms.TextInput(attrs={'type': 'color'}),
            'meta_description': forms.Textarea(attrs={'rows': 3}),
            'footer_text': forms.Textarea(attrs={'rows': 3}),
        }

    def clean_logo(self):
        uploaded = self.cleaned_data.get('logo')
        if uploaded and hasattr(uploaded, 'content_type'):
            return optimize_uploaded_image(uploaded)
        return uploaded

    def clean_primary_color(self):
        return validate_hex_color(self.cleaned_data.get('primary_color', ''))

    def clean_secondary_color(self):
        return validate_hex_color(self.cleaned_data.get('secondary_color', ''))


class RSSFeedSourceForm(forms.ModelForm):
    class Meta:
        model = RSSFeedSource
        fields = ['name', 'feed_url', 'default_category', 'is_active']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['default_category'].queryset = Category.objects.order_by('name')


class StaffCreateForm(forms.Form):
    username = forms.CharField(max_length=150)
    email = forms.EmailField(required=False)
    password = forms.CharField(min_length=8, widget=forms.PasswordInput)

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError('That username is already taken.')
        return username
