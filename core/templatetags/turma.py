"""Template tags and filters available in every template (registered as a builtin in settings).

    {% icon "ticket" %}                       inline SVG icon (Appendix B)
    {% vt %}                                  verified check
    {% avatar user %} / {% avatar club "lg" %} / {% avatar icon="users" color="c2" %}
    {{ dt|rel_short }} {{ dt|time_text }} {{ ev.start|eyebrow }} …   formatters from core.fmt
    {% qs request page=2 %}                   current query string with overrides
    {% asset "js/turma.js" %}                 static URL + ?v=<last modified>, so browsers never run a stale copy
"""

import os

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.utils.html import escape, format_html
from django.utils.safestring import SafeString, mark_safe

from core import fmt
from core.icons import ICONS

register = template.Library()

_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
    'stroke-linecap="round" stroke-linejoin="round">{}</svg>'
)


def icon_html(name: str, cls: str = "") -> SafeString:
    classes = f"ic {cls}".strip()
    return mark_safe(f'<i class="{classes}" aria-hidden="true">{_SVG.format(ICONS.get(name, ""))}</i>')


@register.simple_tag
def icon(name: str, cls: str = "") -> SafeString:
    return icon_html(name, cls)


@register.simple_tag
def vt() -> SafeString:
    return mark_safe(
        '<i class="ic vt" title="Verified BC student" aria-label="Verified BC student" role="img">'
        f'{_SVG.format(ICONS["verified"])}</i>'
    )


@register.simple_tag
def avatar(obj=None, size: str = "", extra: str = "", icon: str = "", color: str | None = None,
           initials: str = "", label: str = "") -> SafeString:
    """Avatar circle for a user or club (`.av`, sizes s/lg/xl, `sq`), or an icon avatar."""
    classes = ["av"]
    if size:
        classes.append(size)
    col = color if color is not None else (getattr(obj, "color", "") if obj is not None else "")
    if col:
        classes.append(col)
    if extra:
        classes.append(extra)
    cls = " ".join(classes)
    aria = f' aria-label="{escape(label)}" role="img"' if label else ' aria-hidden="true"'
    if icon:
        return mark_safe(f'<span class="{cls}"{aria}>{icon_html(icon)}</span>')
    photo = getattr(obj, "photo_url", "") if obj is not None else ""
    if photo:
        name = getattr(obj, "name", "")
        return format_html('<span class="{}"><img src="{}" alt="{}’s photo"></span>', cls, photo, name)
    text = initials or (getattr(obj, "initials", "") if obj is not None else "")
    return format_html('<span class="{}"{}>{}</span>', cls, mark_safe(aria), text)


@register.simple_tag
def asset(path: str) -> str:
    """Static URL with the file's modified time appended, so a changed CSS/JS file gets a new URL."""
    found = finders.find(path)
    try:
        return f"{static(path)}?v={int(os.path.getmtime(found))}" if found else static(path)
    except OSError:
        return static(path)


@register.simple_tag
def qs(request, **overrides) -> str:
    """Query string of the current request with overrides; None/'' removes a key."""
    q = request.GET.copy()
    for k, v in overrides.items():
        if v in (None, ""):
            q.pop(k, None)
        else:
            q[k] = v
    s = q.urlencode()
    return f"?{s}" if s else "?"


@register.filter
def get(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.filter
def has(seq, item) -> bool:
    try:
        return item in seq
    except TypeError:
        return False


# ---- formatters (thin wrappers around core.fmt) ----

for _name in [
    "rel_short", "rel_ago", "rel_long", "rel_notif", "time_text", "eyebrow", "short_date", "day_time",
    "month_day", "date_tile", "flyer_date", "when_short", "day_separator", "class_year_short",
    "compact_count", "first_name", "major_short", "price_text", "area_campus",
    "weekday_short", "month_short",
]:
    register.filter(_name, getattr(fmt, _name))


@register.filter
def range_with(start, end) -> str:
    """{{ ev.start|range_with:ev.end }} → '7–10pm'"""
    return fmt.range_text(start, end)


@register.filter
def long_date(start, end) -> str:
    """{{ ev.start|long_date:ev.end }} → 'Fri Oct 17 · 7–10pm'"""
    return fmt.long_date(start, end)


@register.filter
def day_range(start, end) -> str:
    """{{ ev.start|day_range:ev.end }} → 'Fri 7–10pm'"""
    return fmt.day_range(start, end)


@register.filter
def name_year(user) -> str:
    return fmt.name_with_year(user.name, user.class_year)


@register.filter
def and_list(items) -> str:
    return fmt.and_list(list(items))


@register.filter
def money(v) -> str:
    """$40 / Free"""
    return fmt.price_text(v)


@register.filter
def plural_of(n, word: str) -> str:
    """{{ n|plural_of:"member" }} → '1 member' / '3 members'"""
    return fmt.plural(int(n), word)
