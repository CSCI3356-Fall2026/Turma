"""Dashboard pages.

/dashboard   your activity: events you went to and events you hosted, over a chosen period
             (?range=…&from=…&to=…&compare=…, see analytics/periods.py; ?tab=attending|hosting).
"""

from django.shortcuts import render
from django.urls import path

from core.fmt import today

from .periods import parse_range
from .user_stats import earliest_day, user_dashboard

TABS = ("attending", "hosting")


def my_dashboard(request):
    me = request.user
    sel = parse_range(request.GET, earliest=earliest_day(me))
    tab = request.GET.get("tab") if request.GET.get("tab") in TABS else TABS[0]
    return render(request, "analytics/me.html", {
        "d": user_dashboard(me, sel), "sel": sel, "tab": tab, "keep": {"tab": tab}, "today": today(),
    })


urlpatterns = [
    path("dashboard", my_dashboard, name="my_dashboard"),
]
