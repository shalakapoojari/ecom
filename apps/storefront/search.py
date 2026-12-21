"""Storefront product search with MySQL FULLTEXT and SQLite-compatible fallback."""

import re
from django.db import connection
from django.db.models import FloatField, Q
from django.db.models.expressions import RawSQL
from apps.catalog.models import Product
from apps.catalog.querysets import product_card_queryset
from apps.storefront.models import SearchQuery


def search_products(query: str, queryset=None, request=None):
    """Filter product results by query and record the total result count."""
    query = (query or "").strip()[:255]
    results = product_card_queryset(queryset if queryset is not None else Product.objects.all())
    if len(query) < 2:
        return results

    if connection.vendor == "mysql":
        tokens = re.findall(r"[\w]+", query, flags=re.UNICODE)
        if not tokens:
            results = results.none()
        else:
            boolean_query = " ".join(f"+{token}*" for token in tokens)
            table = connection.ops.quote_name(Product._meta.db_table)
            fields = ", ".join(connection.ops.quote_name(name) for name in ("name", "short_description", "description"))
            match = RawSQL(
                f"MATCH({table}.{fields.replace(', ', f', {table}.')}) AGAINST (%s IN BOOLEAN MODE)",
                (boolean_query,),
                output_field=FloatField(),
            )
            results = results.annotate(search_score=match).filter(search_score__gt=0).order_by("-search_score")
    else:
        results = results.filter(
            Q(name__icontains=query)
            | Q(short_description__icontains=query)
            | Q(description__icontains=query)
            | Q(category__name__icontains=query)
        )

    if request is not None and request.GET.get("page", "1") == "1":
        from django.core.cache import cache
        digest = __import__("hashlib").sha256(query.casefold().encode()).hexdigest()
        key = f"search-log:{request.session.session_key or 'new'}:{digest}"
        if not cache.get(key):
            SearchQuery.objects.create(query=query, result_count=results.count())
            cache.set(key, True, timeout=600)
    return results
