"""Template helpers for market components ({% load market_tags %})."""

from django import template

from market import services as svc

register = template.Library()


@register.simple_tag
def interested_buyers(item):
    """{% interested_buyers item as buyers %} — people who messaged about the listing."""
    return svc.interested_buyers(item)
