"""Time and text formatting (spec §7.2). Everything renders in America/New_York."""

from datetime import date, datetime, timedelta

from .clock import ET, now

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS_LONG = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def et(dt: datetime) -> datetime:
    return dt.astimezone(ET)


def today() -> date:
    return et(now()).date()


def days_between(a: datetime | date, b: datetime | date) -> int:
    """Whole ET calendar days from a to b."""
    da = et(a).date() if isinstance(a, datetime) else a
    db = et(b).date() if isinstance(b, datetime) else b
    return (db - da).days


def is_today(dt: datetime) -> bool:
    return et(dt).date() == today()


def start_of_day(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=ET)


def weekday_short(dt: datetime) -> str:
    return WEEKDAYS[et(dt).weekday()]


def month_short(dt: datetime) -> str:
    return MONTHS[et(dt).month - 1]


# ---------- clock times ----------

def _hm(dt: datetime) -> tuple[int, int, str]:
    d = et(dt)
    mer = "am" if d.hour < 12 else "pm"
    h12 = d.hour % 12 or 12
    return h12, d.minute, mer


def _hm_text(h12: int, minute: int) -> str:
    return f"{h12}:{minute:02d}" if minute else f"{h12}"


def time_text(dt: datetime) -> str:
    """'7pm', '7:30pm'"""
    h, m, mer = _hm(dt)
    return f"{_hm_text(h, m)}{mer}"


def range_text(start: datetime, end: datetime) -> str:
    """'7–10pm' (shared meridiem) or '11am–2pm'."""
    h1, m1, mer1 = _hm(start)
    h2, m2, mer2 = _hm(end)
    if mer1 == mer2:
        return f"{_hm_text(h1, m1)}–{_hm_text(h2, m2)}{mer2}"
    return f"{_hm_text(h1, m1)}{mer1}–{_hm_text(h2, m2)}{mer2}"


def eyebrow(dt: datetime) -> str:
    """'SAT · 8PM'"""
    return f"{weekday_short(dt)} · {time_text(dt)}".upper()


def short_date(dt: datetime) -> str:
    """'Fri Oct 17'"""
    d = et(dt)
    return f"{WEEKDAYS[d.weekday()]} {MONTHS[d.month - 1]} {d.day}"


def long_date(start: datetime, end: datetime) -> str:
    """'Fri Oct 17 · 7–10pm'"""
    return f"{short_date(start)} · {range_text(start, end)}"


def day_range(start: datetime, end: datetime) -> str:
    """'Fri 7–10pm'"""
    return f"{weekday_short(start)} {range_text(start, end)}"


def day_time(dt: datetime) -> str:
    """'Wed 6pm'"""
    return f"{weekday_short(dt)} {time_text(dt)}"


def month_day(dt: datetime | date) -> str:
    """'Oct 3'"""
    d = et(dt) if isinstance(dt, datetime) else dt
    return f"{MONTHS[d.month - 1]} {d.day}"


def date_tile(dt: datetime) -> dict[str, str]:
    """Weekday eyebrow if the date is within the next 7 days, else the month."""
    diff = days_between(now(), dt)
    d = et(dt)
    eb = WEEKDAYS[d.weekday()] if 0 <= diff < 7 else MONTHS[d.month - 1]
    return {"eyebrow": eb.upper(), "day": str(d.day)}


def flyer_date(dt: datetime) -> dict[str, str]:
    """'TONIGHT' + '7PM' when the event starts today at or after 5pm, else month + day."""
    d = et(dt)
    if is_today(dt) and d.hour >= 17:
        return {"small": "TONIGHT", "big": time_text(dt).upper()}
    return {"small": MONTHS[d.month - 1].upper(), "big": str(d.day)}


def when_short(dt: datetime) -> str:
    """'Tonight 7pm', 'Tomorrow 7pm', 'Wed 6pm', 'Nov 5 6pm'."""
    diff = days_between(now(), dt)
    if diff == 0:
        return f"Tonight {time_text(dt)}" if et(dt).hour >= 17 else f"Today {time_text(dt)}"
    if diff == 1:
        return f"Tomorrow {time_text(dt)}"
    if 1 < diff < 7:
        return day_time(dt)
    return f"{month_day(dt)} {time_text(dt)}"


# ---------- relative times ----------

def _ago_seconds(dt: datetime) -> float:
    return max(0.0, (now() - dt).total_seconds())


def rel_short(dt: datetime) -> str:
    """Posts: '20m', '1h', '3h', '1d'."""
    s = _ago_seconds(dt)
    if s < 60:
        return "now"
    m = int(s // 60)
    if m < 60:
        return f"{m}m"
    h = m // 60
    if h < 24:
        return f"{h}h"
    d = h // 24
    if d < 7:
        return f"{d}d"
    return f"{d // 7}w"


def rel_ago(dt: datetime) -> str:
    """Tiles: '2m ago', '1h ago', '1d ago'."""
    r = rel_short(dt)
    return "just now" if r == "now" else f"{r} ago"


def rel_long(dt: datetime) -> str:
    """Listing detail: '1 hour', '2 minutes'."""
    m = int(_ago_seconds(dt) // 60)

    def p(n: int, w: str) -> str:
        return f"{n} {w}{'' if n == 1 else 's'}"

    if m < 1:
        return "a moment"
    if m < 60:
        return p(m, "minute")
    h = m // 60
    if h < 24:
        return p(h, "hour")
    d = h // 24
    if d < 7:
        return p(d, "day")
    return p(d // 7, "week")


def rel_notif(dt: datetime) -> str:
    """Notifications: '5m ago', '2h ago', 'Yesterday', then 'Mon', then 'Oct 3'."""
    days = days_between(dt, now())
    if days <= 0:
        return rel_ago(dt)
    if days == 1:
        return "Yesterday"
    if days < 7:
        return weekday_short(dt)
    return month_day(dt)


def day_separator(dt: datetime) -> str:
    """Message day separators: 'Today', 'Yesterday', 'Mon, Oct 13'."""
    days = days_between(dt, now())
    if days <= 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    d = et(dt)
    return f"{WEEKDAYS[d.weekday()]}, {MONTHS[d.month - 1]} {d.day}"


def greeting() -> str:
    h = et(now()).hour
    if h < 12:
        return "Good morning"
    if h < 17:
        return "Good afternoon"
    return "Good evening"


# ---------- text ----------

def class_year_short(y: str | int | None) -> str:
    """'’29' or 'Grad'."""
    if y in (None, ""):
        return ""
    if str(y) == "Grad":
        return "Grad"
    return f"’{str(y)[-2:]}"


def name_with_year(name: str, y: str | int | None) -> str:
    s = class_year_short(y)
    return f"{name} {s}" if s else name


def compact_count(n: int) -> str:
    """1200 → '1.2k'."""
    if n < 1000:
        return str(n)
    k = n / 1000
    return f"{k:.0f}k" if k == int(k) else f"{k:.1f}".rstrip("0").rstrip(".") + "k"


def and_list(items: list[str]) -> str:
    """'A', 'A and B', 'A, B and C' (no Oxford comma)."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def first_name(name: str) -> str:
    return name.split(" ")[0]


def major_short(major: str | None) -> str:
    """Home: Computer Science → CS, others in full."""
    if not major:
        return ""
    return "CS" if major == "Computer Science" else major


def major_profile_short(major: str | None) -> str:
    """Profile: Computer Science → CS, Economics → Econ, others in full."""
    if not major:
        return ""
    return {"Computer Science": "CS", "Economics": "Econ"}.get(major, major)


def price_text(price: float | int) -> str:
    if not price:
        return "Free"
    return f"${int(price)}" if float(price).is_integer() else f"${price:.2f}"


def area_campus(area: str) -> str:
    """'Lower Campus', 'Newton Campus', 'off campus'."""
    return "off campus" if area == "Off-campus" else f"{area} Campus"


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def week_bounds(d: date) -> tuple[date, date]:
    """Monday..Sunday of the week containing d."""
    start = d - timedelta(days=d.weekday())
    return start, start + timedelta(days=6)
