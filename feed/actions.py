"""Shared post actions: like and comment (used on Home and club pages)."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

from accounts.services import ServiceError
from core.http import done

from . import services as svc
from .models import Post


@require_POST
def like(request: HttpRequest, post_id: str) -> HttpResponse:
    post = get_object_or_404(Post, pk=post_id)
    liked, count = svc.toggle_like(request.user, post)
    return done(request, liked=liked, count=count)


@require_POST
def comment(request: HttpRequest, post_id: str) -> HttpResponse:
    post = get_object_or_404(Post, pk=post_id)
    try:
        cm = svc.add_comment(request.user, post, request.POST.get("text", ""))
    except ServiceError as e:
        return done(request, error=str(e))
    html = render_to_string("components/post_comment.html", {"cm": cm}, request=request)
    count = post.comment_count
    return done(
        request,
        append={f".post-cmts-{post.pk}": html},
        remove=[f".post-nocmts-{post.pk}"],
        replace={f".cmt-count-{post.pk}": f'<span class="cmt-count-{post.pk}">{count}</span>'},
    )
