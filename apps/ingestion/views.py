import hmac

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.ingestion.services import sync_news


def _is_authorized_sync_request(request) -> bool:
    secrets_pool = [
        (getattr(settings, 'SYNC_SECRET', '') or '').strip(),
        (getattr(settings, 'CRON_SECRET', '') or '').strip(),
    ]
    valid_secrets = [s for s in secrets_pool if s]
    if not valid_secrets:
        return False

    sync_header = (request.headers.get('X-Sync-Secret') or '').strip()
    auth_header = (request.headers.get('Authorization') or '').strip()
    bearer = auth_header[7:].strip() if auth_header.lower().startswith('bearer ') else ''
    candidates = [c for c in (sync_header, bearer) if c]
    return any(hmac.compare_digest(secret, candidate) for secret in valid_secrets for candidate in candidates)


@csrf_exempt
@require_POST
def internal_sync_view(request):
    """Protected webhook endpoint triggered by GitHub Actions or Vercel Schedules."""
    if not _is_authorized_sync_request(request):
        return JsonResponse({'success': False, 'message': 'Forbidden'}, status=403)

    provider = (request.GET.get('provider') or 'all').strip()
    pretranslate_inline = bool(
        getattr(settings, 'AUTO_TRANSLATE_ON_VIEW', True)
        and not getattr(settings, 'ALLOW_BACKGROUND_THREADS', True)
    )
    log = sync_news(provider, sync_pretranslate=pretranslate_inline)
    return JsonResponse(
        {
            'success': log.status != 'failed',
            'provider': log.provider,
            'status': log.status,
            'fetched': log.fetched_count,
            'inserted': log.inserted_count,
            'skipped_duplicates': log.skipped_duplicates,
            'error_message': log.error_message,
        }
    )
