import html
import re
import secrets
from io import BytesIO
from urllib.parse import parse_qs, urlparse

import nh3
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils.html import strip_tags
from PIL import Image, ImageOps, UnidentifiedImageError

HEX_COLOR_RE = re.compile(r'^#[0-9A-Fa-f]{6}$')
YOUTUBE_ID_RE = re.compile(r'^[A-Za-z0-9_-]{11}$')
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_HTML_TAGS = {
    'p', 'br', 'div', 'strong', 'b', 'em', 'i', 'u', 's',
    'h2', 'h3', 'h4', 'ul', 'ol', 'li', 'blockquote',
    'a', 'code', 'pre', 'hr',
}
ALLOWED_HTML_ATTRS = {
    'a': {'href', 'title'},
}


def validate_hex_color(value: str) -> str:
    """Validate and normalize #RRGGBB hex color values."""
    cleaned = (value or '').strip()
    if not HEX_COLOR_RE.match(cleaned):
        raise ValidationError('Color must be a valid 6-digit hex code like #e31e24.')
    return cleaned.lower()


def extract_youtube_embed(url: str) -> str:
    """
    Parse a YouTube watch, short, live, embed, or youtu.be URL into an embed URL.
    Supports any query parameter ordering (e.g. ?si=...&v=...).
    """
    raw = (url or '').strip()
    if not raw:
        return ''

    parsed = urlparse(raw)
    host = parsed.netloc.lower().lstrip('www.')
    path_parts = [p for p in parsed.path.split('/') if p]
    video_id = ''

    if host == 'youtu.be' and path_parts:
        video_id = path_parts[0]
    elif host in {'youtube.com', 'm.youtube.com', 'youtube-nocookie.com'}:
        if parsed.path == '/watch':
            video_id = (parse_qs(parsed.query).get('v') or [''])[0]
        elif len(path_parts) >= 2 and path_parts[0] in {'embed', 'shorts', 'live'}:
            video_id = path_parts[1]

    if YOUTUBE_ID_RE.match(video_id):
        return f'https://www.youtube.com/embed/{video_id}'
    return ''


def sanitize_rich_html(raw_html: str) -> str:
    """Sanitize article HTML body against XSS while keeping safe editorial formatting."""
    text = (raw_html or '').strip()
    if not text:
        return ''
    return nh3.clean(
        text,
        tags=ALLOWED_HTML_TAGS,
        attributes=ALLOWED_HTML_ATTRS,
        url_schemes={'http', 'https', 'mailto'},
        link_rel='noopener noreferrer nofollow',
    )


def html_to_plain_excerpt(raw_html: str, max_length: int = 220) -> str:
    """Convert HTML or text into a clean single-line summary excerpt."""
    plain = html.unescape(strip_tags(raw_html or ''))
    plain = re.sub(r'\s+', ' ', plain).strip()
    if len(plain) <= max_length:
        return plain
    truncated = plain[: max_length - 1].rsplit(' ', 1)[0]
    return f'{truncated}…'


def optimize_uploaded_image(uploaded_file) -> ContentFile:
    """
    Validate an uploaded image (<= 5 MB), normalize EXIF orientation,
    downscale above 1400px, and compress to WebP.
    """
    if uploaded_file.size > MAX_UPLOAD_BYTES:
        raise ValidationError('Image must be 5 MB or smaller.')

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as probe:
            probe.verify()
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ('RGB', 'RGBA'):
                img = img.convert('RGBA' if 'A' in img.getbands() else 'RGB')
            img.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            img.save(buffer, format='WEBP', quality=84, method=6)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError('Only valid JPG, PNG, WEBP, or GIF images are allowed.') from exc

    filename = f'{secrets.token_hex(12)}.webp'
    return ContentFile(buffer.getvalue(), name=filename)


def get_client_ip(request) -> str:
    """Return client IP; only inspect X-Forwarded-For when behind a trusted proxy."""
    if getattr(settings, 'TRUST_PROXY_HEADERS', False):
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
        if forwarded:
            return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', 'unknown')
