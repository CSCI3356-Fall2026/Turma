"""Dashboard filters: what each select offers and what was picked. They sit in the same GET form
as the period (templates/analytics/_range.html), so a filter applies to every tab and survives a
period change. An unknown value is ignored, never an error.

Club insights:  event=<club event id>  year=<class year | "none">  interest=<interest label>
Your dashboard: club=<club id | "personal">  tag=<interest label>  event=<your event id>
"""

from dataclasses import dataclass, field

from accounts.models import CLASS_YEAR_CHOICES
from core.fmt import month_day
from core.interests import INTEREST_THEMES, INTERESTS

NO_YEAR = "none"  # the class-year filter value for "Not listed"
PERSONAL = "personal"  # the club filter value for events posted without a club


@dataclass
class Filter:
    name: str  # the query parameter
    label: str  # the select's label
    value: str = ""  # "" = all
    options: list[tuple[str, str]] = field(default_factory=list)  # (value, text)
    groups: list[tuple[str, list[tuple[str, str]]]] = field(default_factory=list)  # optgroups instead
    all_text: str = "All"
    note: str = ""  # shown under the controls while active (e.g. which tab it affects)

    @property
    def active(self) -> bool:
        return bool(self.value)

    @property
    def value_text(self) -> str:
        for v, text in self.options + [o for _, opts in self.groups for o in opts]:
            if v == self.value:
                return text
        return ""


def pick(params, name: str, allowed) -> str:
    """The parameter's value if it's one of `allowed`, else "" (no filter)."""
    value = (params.get(name) or "").strip()
    return value if value in allowed else ""


def interest_filter(params, name: str, label: str) -> Filter:
    groups = [(theme, [(i, i) for i in labels]) for theme, labels in INTEREST_THEMES.items()]
    return Filter(name, label, pick(params, name, INTERESTS), groups=groups, all_text="Any interest")


def year_filter(params) -> Filter:
    options = [(y, "Grad students" if y == "Grad" else f"Class of {y}") for y, _ in CLASS_YEAR_CHOICES]
    options.append((NO_YEAR, "Year not listed"))
    return Filter("year", "Class year", pick(params, "year", {v for v, _ in options}), options,
                  all_text="Every year")


def event_filter(params, events: list[dict], label: str = "Event") -> Filter:
    """`events`: dicts with id, title and start (newest first), e.g. from event_stats.event_rows."""
    options = [(e["id"], f"{e['title']} · {month_day(e['start'])}") for e in events]
    return Filter("event", label, pick(params, "event", {v for v, _ in options}), options, all_text="All events")


def active(filters: list[Filter]) -> bool:
    return any(f.active for f in filters)
