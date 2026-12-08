"""How an event card looks to one viewer: the display text the card templates need, built on
services.card(). Used by the events pages and by the profile "Upcoming" tab."""

import re
import zlib
from dataclasses import dataclass

from accounts.models import COLOR_CHOICES
from core.fmt import MONTHS, WEEKDAYS, et, range_text

from . import services as svc
from .models import Event

# An event without a flyer gets a solid banner in one of the avatar colors (#26), picked from its
# first tag so every "Running" event shares a color. "" is maroon, the default avatar color.
BANNER_COLORS = [value for value, _ in COLOR_CHOICES]
BLURB_MAX = 78  # characters; keeps every card's description to two lines
FRIENDS_SHOWN = 3  # profile pictures in a card's "connections going" stack (#54)
_FIRST_SENTENCE = re.compile(r"^.*?[.!?](?=\s|$)", re.S)


def blurb(text: str, limit: int = BLURB_MAX) -> tuple[str, bool]:
    """The description cut after its first sentence (and at most `limit` characters, on a word
    boundary). Returns (text, was_cut)."""
    text = " ".join((text or "").split())
    if not text:
        return "", False
    m = _FIRST_SENTENCE.match(text)
    short = m.group(0) if m else text
    if len(short) > limit:
        short = short[:limit].rsplit(" ", 1)[0]
    if len(short) < len(text):
        return short.rstrip(".,;:!?") + "…", True
    return short, False


def host_url(me, ev: Event) -> str:
    """Where the host line links: the club's page (/clubs/<id>, on main) when the event is posted
    under a club, else the student who posted it."""
    if ev.host_club_id:
        return f"/clubs/{ev.host_club_id}"
    return "/profile" if ev.created_by_id == me.pk else f"/u/{ev.created_by_id}"


def host_initials(name: str) -> str:
    words = [w for w in name.split() if w[:1].isalnum()]
    caps = [w for w in words if w[0].isupper()] or words
    return "".join(w[0] for w in caps[:2]).upper()


def banner_color(tags) -> str:
    """The avatar color class for an event's typographic banner. Stable across restarts (crc32,
    not hash()), so a tag keeps its color. No tags: maroon."""
    if not tags:
        return BANNER_COLORS[0]
    return BANNER_COLORS[zlib.crc32(str(tags[0]).encode()) % len(BANNER_COLORS)]


def full_date(ev: Event) -> str:
    start = et(ev.start)
    return f"{start.strftime('%A')}, {MONTHS[start.month - 1]} {start.day}"


@dataclass
class CardView:
    """One event as the card shows it to one viewer."""

    card: svc.EventCard
    banner: str       # the flyer's URL, or "" when there's no flyer
    banner_alt: str
    banner_color: str  # avatar color class for the no-flyer banner ("" is maroon)
    has_flyer: bool
    dow: str          # "THU"
    day: str          # "19"
    full_date: str    # "Thursday, Nov 19"
    time: str         # "9–11pm"
    blurb: str
    blurb_cut: bool
    count: str        # "18/30 going" or "42 going"
    host_url: str
    host_initials: str
    friends: list      # up to FRIENDS_SHOWN connections going, latest RSVP first (#54)
    friends_more: int  # connections going beyond those, shown as "+N"
    friends_line: str  # "Jane D. is going", "Jane D. and 2 other connections going", or ""

    @property
    def event(self) -> Event:
        return self.card.event


def friends_line(friends) -> str:
    """The line beside a card's avatar stack, naming the most recent connection to RSVP."""
    if not friends:
        return ""
    first, rest = friends[0].name, len(friends) - 1
    if not rest:
        return f"{first} is going"
    return f"{first} and {rest} other connection{'s' if rest != 1 else ''} going"


def card_view(me, ev: Event) -> CardView:
    return card_views(me, [ev])[0]


def card_views(me, events) -> list[CardView]:
    """Every card on a page, built from svc.cards() so the queries don't grow with the cards."""
    return [_view(me, c) for c in svc.cards(me, events)]


def _view(me, c: svc.EventCard) -> CardView:
    ev = c.event
    start = et(ev.start)
    text, cut = blurb(ev.description)
    count = f"{c.going}/{ev.capacity} going" if ev.capacity is not None else f"{c.going} going"
    return CardView(
        card=c,
        banner=ev.flyer_url or "",
        banner_alt=f"Flyer for {ev.title}" if ev.flyer_url else "",
        banner_color=banner_color(ev.interest_tags),
        has_flyer=bool(ev.flyer_url),
        dow=WEEKDAYS[start.weekday()].upper(),
        day=str(start.day),
        full_date=full_date(ev),
        time=range_text(ev.start, ev.end),
        blurb=text,
        blurb_cut=cut,
        count=count,
        host_url=host_url(me, ev),
        host_initials=host_initials(c.host_name),
        friends=c.friends_going[:FRIENDS_SHOWN],
        friends_more=max(0, len(c.friends_going) - FRIENDS_SHOWN),
        friends_line=friends_line(c.friends_going),
    )
