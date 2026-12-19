import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.utils import html_to_plain_excerpt
from apps.news.models import Article, StoryCluster

STOPWORDS = {
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'been', 'but', 'by', 'for', 'from',
    'has', 'have', 'he', 'her', 'his', 'how', 'in', 'into', 'is', 'it', 'its',
    'new', 'news', 'no', 'not', 'of', 'on', 'or', 'out', 'over', 'said', 'says',
    'she', 'so', 'than', 'that', 'the', 'their', 'them', 'then', 'there', 'they',
    'this', 'to', 'today', 'top', 'under', 'up', 'was', 'were', 'what', 'when',
    'where', 'which', 'who', 'why', 'will', 'with', 'would', 'you', 'your',
    'amid', 'after', 'before', 'during', 'latest', 'update', 'updates', 'report',
    'reports', 'watch', 'live', 'video', 'breaking', 'india',
}

CLICKBAIT_PHRASES = (
    "you won't believe",
    'shocking',
    'exposed',
    'secret truth',
    'miracle',
    'must watch',
    'gone wrong',
    'unbelievable',
    'jaw dropping',
)

MANUAL_OVERRIDE_STATUSES = {
    Article.VerificationStatus.VERIFIED_TRUE,
    Article.VerificationStatus.DISPUTED,
    Article.VerificationStatus.MISLEADING,
}

ACRONYM_ALLOWLIST = {
    'ISRO', 'NASA', 'FIFA', 'BCCI', 'AIIMS', 'CBSE', 'UPSC',
    'RBI', 'GDP', 'GST', 'NATO', 'BRICS', 'IPL', 'LIVE',
}


def tokenize_headline(title: str) -> set[str]:
    """Extract significant lowercase content tokens from a headline."""
    words = re.findall(r'[a-z0-9]+', (title or '').lower())
    return {w for w in words if len(w) >= 3 and w not in STOPWORDS}


def headlines_match(tokens_a: set[str], tokens_b: set[str]) -> bool:
    """Return True if two headlines likely describe the same real-world event."""
    if len(tokens_a) < 2 or len(tokens_b) < 2:
        return False
    shared = tokens_a & tokens_b
    if len(shared) < 2:
        return False
    union = tokens_a | tokens_b
    jaccard = len(shared) / len(union)
    overlap_min = len(shared) / min(len(tokens_a), len(tokens_b))
    return (len(shared) >= 3 and overlap_min >= 0.45) or jaccard >= 0.32


def evaluate_tone_and_score(article: Article, source_count: int) -> tuple[int, list[str]]:
    """Compute rule-based credibility score (0-100) and user-facing context notes."""
    notes: list[str] = []
    score = 72 if article.source_type == Article.SourceType.MANUAL else 62

    if source_count >= 3:
        score += 24
        notes.append(f'Corroborated across {source_count} independent outlets.')
    elif source_count == 2:
        score += 14
        notes.append('Corroborated by 2 independent outlets.')
    else:
        notes.append(f'Single-source report currently from {article.source_name}.')

    title = article.title or ''
    caps_words = [w for w in re.findall(r'\b[A-Z]{4,}\b', title) if w not in ACRONYM_ALLOWLIST]
    lower_title = title.lower()
    has_clickbait = (
        len(caps_words) >= 3
        or '!!' in title
        or '?!' in title
        or any(phrase in lower_title for phrase in CLICKBAIT_PHRASES)
    )
    if has_clickbait:
        score -= 18
        notes.append('Headline tone alert: sensationalist phrasing or excessive capitalization detected.')
    else:
        notes.append('Headline tone check: neutral factual style.')

    notes.append('Verification basis: automated multi-source corroboration and tone analysis.')
    return max(10, min(98, score)), notes


def _build_score_updates(member: Article, source_count: int, now) -> dict:
    updates: dict = {}
    if not (member.brief_summary or '').strip():
        updates['brief_summary'] = html_to_plain_excerpt(
            member.content or member.excerpt,
            max_length=360,
        )
    if member.verification_status not in MANUAL_OVERRIDE_STATUSES:
        score, notes = evaluate_tone_and_score(member, source_count)
        new_status = (
            Article.VerificationStatus.MULTI_SOURCE
            if source_count >= 2
            else Article.VerificationStatus.UNVERIFIED
        )
        updates.update(
            {
                'verification_status': new_status,
                'credibility_score': score,
                'fact_check_notes': '\n'.join(notes),
                'checked_at': now,
            }
        )
    return updates


def score_single_article(article: Article) -> None:
    """Compute baseline single-source score without creating an orphan StoryCluster."""
    updates = _build_score_updates(article, source_count=1, now=timezone.now())
    if updates:
        Article.objects.filter(pk=article.pk).update(**updates)


def recompute_cluster_scores(cluster: StoryCluster) -> None:
    """
    Recompute scores for all members of a StoryCluster.
    Dissolves the cluster automatically if fewer than 2 published stories remain.
    """
    members = list(cluster.articles.all())
    if not members:
        cluster.delete()
        return

    published_members = [m for m in members if m.status == Article.Status.PUBLISHED]
    if len(published_members) < 2:
        now = timezone.now()
        for member in members:
            updates = _build_score_updates(member, source_count=1, now=now)
            updates['cluster'] = None
            Article.objects.filter(pk=member.pk).update(**updates)
        cluster.delete()
        return

    published_sources = {
        m.source_name.strip().lower()
        for m in published_members
        if m.source_name
    }
    source_count = max(1, len(published_sources))
    now = timezone.now()

    for member in members:
        updates = _build_score_updates(member, source_count=source_count, now=now)
        if updates:
            Article.objects.filter(pk=member.pk).update(**updates)


def cluster_and_score_article(article: Article, force_rematch: bool = False) -> StoryCluster | None:
    """
    Match a published article against recent published stories.
    Creates/joins a StoryCluster only when >= 2 articles cover the same event.
    """
    if article.status != Article.Status.PUBLISHED or force_rematch:
        if article.cluster_id:
            old_cluster = article.cluster
            Article.objects.filter(pk=article.pk).update(cluster=None)
            article.cluster = None
            recompute_cluster_scores(old_cluster)
        if article.status != Article.Status.PUBLISHED:
            article.refresh_from_db()
            return None

    ref_time = article.published_at or timezone.now()
    window_start = ref_time - timedelta(hours=72)
    window_end = ref_time + timedelta(hours=72)

    tokens = tokenize_headline(article.title)
    matched_cluster: StoryCluster | None = article.cluster

    if matched_cluster is None and len(tokens) >= 2:
        candidates = (
            Article.objects.filter(
                status=Article.Status.PUBLISHED,
                published_at__range=(window_start, window_end),
            )
            .exclude(pk=article.pk)
            .select_related('cluster')
            .order_by('-published_at')[:120]
        )
        for cand in candidates:
            if headlines_match(tokens, tokenize_headline(cand.title)):
                if cand.cluster is not None:
                    matched_cluster = cand.cluster
                else:
                    matched_cluster = StoryCluster.objects.create(
                        title=cand.title,
                        category=cand.category,
                    )
                    cand.cluster = matched_cluster
                    cand.save(update_fields=['cluster'])
                break

    if matched_cluster is None:
        score_single_article(article)
        article.refresh_from_db()
        return None

    if article.cluster_id != matched_cluster.id:
        article.cluster = matched_cluster
        article.save(update_fields=['cluster'])

    recompute_cluster_scores(matched_cluster)
    article.refresh_from_db()
    return matched_cluster


def cluster_all_published() -> int:
    """
    Cleanly re-cluster and re-score all published articles in memory without
    creating orphan 1-article StoryCluster rows.
    """
    with transaction.atomic():
        Article.objects.update(cluster=None)
        StoryCluster.objects.all().delete()

        articles = list(
            Article.objects.filter(status=Article.Status.PUBLISHED)
            .select_related('category')
            .order_by('published_at', 'id')
        )
        if not articles:
            return 0

        tokenized = [
            (a, tokenize_headline(a.title), a.published_at or a.created_at)
            for a in articles
        ]

        # Build connected groups across articles within +-72h window
        groups: list[list[tuple[Article, set[str], object]]] = []
        for entry in tokenized:
            art, tokens, ref_dt = entry
            if len(tokens) < 2:
                groups.append([entry])
                continue

            placed = False
            for group in groups:
                rep_art, rep_tokens, rep_dt = group[0]
                if abs((ref_dt - rep_dt).total_seconds()) <= 72 * 3600 and headlines_match(tokens, rep_tokens):
                    group.append(entry)
                    placed = True
                    break
            if not placed:
                groups.append([entry])

        now = timezone.now()
        for group in groups:
            members = [g[0] for g in group]
            cluster = None
            if len(members) >= 2:
                cluster = StoryCluster.objects.create(
                    title=members[0].title,
                    category=members[0].category,
                )

            distinct_sources = {
                m.source_name.strip().lower()
                for m in members
                if m.source_name
            }
            source_count = max(1, len(distinct_sources))

            for member in members:
                updates = _build_score_updates(member, source_count=source_count, now=now)
                if cluster is not None:
                    updates['cluster'] = cluster
                if updates:
                    Article.objects.filter(pk=member.pk).update(**updates)

        return len(articles)
