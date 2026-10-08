"""python manage.py seed — wipe the database and load the spec §9 dataset.

Relative times ("5m ago", "1h ago") are anchored to the demo clock start, Fri Oct 17, 2025, 5:30pm ET,
so the seeded app matches the mockups.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Connection, ConnectionRequestLog, EmailLog, Notification, Report, User
from clubs.models import Club, ClubAlert, ClubFile, JoinRequest, Membership
from core.clock import DEMO_START, ET
from events.models import RSVP, Event, EventAlert, EventComment, WaitlistEntry
from feed.models import Post, PostComment
from market.models import Listing, ListingPhoto, Rating
from messaging.models import Message, Thread, ThreadState

T0 = DEMO_START


def mins_ago(m: float) -> datetime:
    return T0 - timedelta(minutes=m)


def hours_ago(h: float) -> datetime:
    return mins_ago(h * 60)


def days_ago(d: float) -> datetime:
    return mins_ago(d * 1440)


def at(y: int, mo: int, d: int, h: int = 0, mi: int = 0) -> datetime:
    return datetime(y, mo, d, h, mi, tzinfo=ET)


USERS = [
    # id, name, initials, color, year, major, extra
    ("u_jordan", "Jordan D.", "JD", "", "2029", "Computer Science", dict(
        minor="Economics", email="jdoe27@bc.edu", bio="Freshman looking for running buddies and an Econ study group.",
        interests=["Running", "Live music", "CS"], events_attended=14)),
    ("u_amara", "Amara K.", "AK", "c2", "2029", "Computer Science", dict(
        bio="CS ’29. Usually at Fulton with too much coffee.", interests=["CS", "Data science"], gradient="g2")),
    ("u_mateo", "Mateo J.", "MJ", "c3", "2029", "Economics", dict(
        bio="Reservoir loops before class. Always down for a run.", interests=["Running", "Finance"], gradient="g3")),
    ("u_priya_s", "Priya S.", "PS", "c5", "2029", "Undeclared", dict(
        bio="Still deciding on a major. Front row at every show.", interests=["Live music", "CS"], gradient="g4")),
    ("u_sarah", "Sarah K.", "SK", "c5", "2026", "Communication", dict(
        bio="Senior, photographer, selling everything before graduation.", interests=["Photography"],
        sales=12, rating=4.9, reply_minutes=60, gradient="g4")),
    ("u_mike", "Mike T.", "MT", "c4", "2027", "Finance", dict(
        bio="Game days and spreadsheets.", interests=["Sports", "Finance"], sales=5, rating=4.8, reply_minutes=120, gradient="g5")),
    ("u_dana", "Dana L.", "DL", "c4", "2028", "Economics", dict(
        bio="Econ and a little bit of everything else.", interests=["Finance", "Entrepreneurship"],
        privacy_bio_interests="connections", gradient="g5")),
    ("u_theo", "Theo B.", "TB", "c3", "2029", "Biology", dict(
        bio="Pre-med, slow runner, fast eater.", interests=["Running", "Pre-med"], gradient="g3")),
    ("u_nora", "Nora W.", "NW", "c2", "2027", "English", dict(
        bio="Theatre kid in an English major’s body.", interests=["Theatre"], gradient="g2")),
    ("u_kai", "Kai R.", "KR", "c5", "2028", "Mathematics", dict(
        bio="Math, miles and photos of both.", interests=["Running", "Data science", "Photography"], gradient="g4")),
    ("u_maya", "Maya R.", "MR", "c5", "2026", "Nursing", dict(interests=["Running"], bio="Running Club president. Ask me about Marathon Monday.")),
    ("u_dev", "Dev P.", "DP", "c2", "2027", "Finance", dict(interests=["Running", "Finance"], bio="Treasurer by day, tempo runs by night.")),
    ("u_sam", "Sam O.", "SO", "c4", "2026", "History", dict(interests=["Running"], bio="Social chair. I plan the post-run brunches.")),
    ("u_priya_n", "Priya N.", "PN", "c5", "2026", "Computer Science", dict(interests=["CS", "Data science"], bio="DSS president. Pandas evangelist.")),
    ("u_leo", "Leo K.", "LK", "c3", "2027", "Mathematics", dict(interests=["Data science"], bio="Events lead at DSS.")),
    ("u_ana", "Ana G.", "AG", "c4", "2026", "Economics", dict(interests=["Finance", "Data science"], bio="DSS treasurer.")),
    ("u_mk", "Mia K.", "MK", "c3", "2028", "Psychology", dict(interests=["Running", "Data science"], bio="Psych major who runs and codes.")),
    ("u_lp", "Lucas P.", "LP", "c5", "2027", "Physics", dict(interests=["CS", "Data science"], bio="Physics, mostly simulations.")),
]

CLUBS = [
    dict(id="c_run", name="BC Running Club", initials="RC", color="c3", gradient="g3", icon="run", category="Sports",
         place="Chestnut Hill", location="Chestnut Hill", meets="Sat 9am · Reservoir", meets_short="Saturdays 9am at the Reservoir",
         contact="@bcrun", members=214, upcoming_label="Upcoming runs", event_noun="run", interests=["Running", "Sports"],
         bio="All paces welcome. We run Saturdays at the Reservoir, road-trip to races and cheer on Marathon Monday. First-timers get a free singlet."),
    dict(id="c_dss", name="Data Science Society", initials="DS", color="c2", gradient="g2", icon="code", category="Academic",
         place="Fulton Hall", location="Fulton Hall", meets="Wed 6pm · Fulton 310", meets_short="Wednesdays 6pm",
         contact="@bcdatasci", members=310, upcoming_label="Upcoming sessions", event_noun="session", interests=["CS", "Data science"],
         bio="Workshops, speaker nights and build weekends for anyone curious about data, from first-time coders to grad students. Come as you are, we’ll bring the snacks."),
    dict(id="c_photo", name="Photography Club", initials="PC", color="c4", gradient="g4", icon="camera", category="Arts",
         place="O’Neill", location="O’Neill steps", meets="Thu 5pm · O’Neill steps", meets_short="Thursdays",
         contact="@bcphoto", members=98, upcoming_label="Upcoming shoots", event_noun="shoot", interests=["Photography"],
         bio="Weekly photo walks around campus and Boston, with shared gear for anyone without a camera."),
    dict(id="c_music", name="Music Club", initials="MC", color="c2", gradient="g1", icon="music", category="Arts",
         place="Lower", location="The Rat", meets="Fri 7pm · The Rat", meets_short="Fridays 7pm at The Rat",
         contact="@bcmusic", members=156, upcoming_label="Upcoming shows", event_noun="show", interests=["Live music"],
         bio="Open mics, acoustic nights and jam sessions for players and listeners alike."),
    dict(id="c_fans", name="Athletics Fan Club", initials="AF", color="c3", gradient="g3", icon="ball", category="Sports",
         place="Mods", location="Mods", meets="Game days", meets_short="Game days", contact="@bcfans", members=420,
         upcoming_label="Upcoming events", event_noun="event", interests=["Sports", "Intramurals"],
         bio="Tailgates, watch parties and the loudest section in Alumni Stadium."),
    dict(id="c_service", name="Service Club", initials="SC", color="c3", gradient="g3", icon="users", category="Service",
         place="Lower", location="Lower", meets="Sat 10am", meets_short="Saturdays 10am", contact="@bcservice", members=88,
         upcoming_label="Upcoming events", event_noun="event", interests=["Service"],
         bio="Weekend service trips around Boston, with shuttles from Lower."),
    dict(id="c_programs", name="Student Programs", initials="SP", color="", gradient="g1", icon="spark", category="Social",
         place="Main campus", location="Main campus", meets="—", meets_short="Events all year", contact="@bcprograms", members=1200,
         upcoming_label="Upcoming events", event_noun="event", interests=[],
         bio="The office behind Welcome Week, the Involvement Fair and late-night programming."),
]

MEMBERSHIPS = [
    ("u_maya", "c_run", "officer", "President"), ("u_dev", "c_run", "officer", "Treasurer"),
    ("u_sam", "c_run", "officer", "Social chair"), ("u_jordan", "c_run", "officer", "Events lead"),
    ("u_mateo", "c_run", "member", ""), ("u_theo", "c_run", "member", ""), ("u_kai", "c_run", "member", ""),
    ("u_mk", "c_run", "member", ""),
    ("u_priya_n", "c_dss", "officer", "President"), ("u_leo", "c_dss", "officer", "Events lead"),
    ("u_ana", "c_dss", "officer", "Treasurer"), ("u_jordan", "c_dss", "member", ""), ("u_amara", "c_dss", "member", ""),
    ("u_kai", "c_dss", "member", ""), ("u_mk", "c_dss", "member", ""), ("u_lp", "c_dss", "member", ""),
    ("u_jordan", "c_photo", "member", ""), ("u_sarah", "c_photo", "member", ""), ("u_kai", "c_photo", "member", ""),
]

EVENTS = [
    dict(id="e_acoustic", title="Acoustic Night at The Rat", host="c_music", type="Music", start=at(2025, 10, 17, 19), end=at(2025, 10, 17, 22),
         place="The Rat", area="Lower", price_note="BC ID required", going=39, going_ids=["u_jordan", "u_amara", "u_mk"], gradient="g1", icon="music",
         description="Live acoustic sets from BC’s best. Shuttle from Newton at 7:30."),
    dict(id="e_modsocial", title="Mod social · sophomores", host="c_programs", type="Social", start=at(2025, 10, 17, 20), end=at(2025, 10, 17, 23),
         place="Mods", area="Lower", going=55, going_ids=["u_mateo", "u_amara", "u_priya_s", "u_sarah", "u_mike"], gradient="g2", icon="ball",
         description="Burgers, lawn games and a DJ at the Mods. Sophomores first, everyone welcome after 9."),
    dict(id="e_watch", title="Watch party vs. Wake Forest", host="c_fans", type="Sports", start=at(2025, 10, 18, 20), end=at(2025, 10, 18, 23),
         place="Mods", area="Lower", price=5, going=120, gradient="g2", icon="ball",
         description="Big screen, loud speakers, snacks included. $5 at the door."),
    dict(id="e_tailgate", title="Game Day tailgate", host="c_fans", type="Sports", start=at(2025, 10, 18, 12), end=at(2025, 10, 18, 16),
         place="Mods", area="Lower", going=1200, gradient="g3", icon="ball",
         description="The biggest tailgate of the fall. Wear maroon and gold."),
    dict(id="e_fair", title="Involvement Fair", host="c_programs", type="Social", start=at(2025, 10, 19, 12), end=at(2025, 10, 19, 16),
         place="Quad", area="Middle", going=0, interested=640, gradient="g1", icon="spark",
         description="Meet 200+ clubs on the Quad. Free food, free merch, sign up for everything."),
    dict(id="e_run_weekly", title="Weekly meetup", host="c_run", type="Sports", start=at(2025, 10, 18, 9), end=at(2025, 10, 18, 10, 30),
         place="Reservoir", area="Off-campus", going=41, going_ids=["u_jordan"], invited_count=60, gradient="g3", icon="run",
         description="Saturday 9am at the Reservoir gate. All paces welcome, first-timers get a free singlet."),
    dict(id="e_run_long", title="Long run, 8 miles", host="c_run", type="Sports", start=at(2025, 10, 25, 8), end=at(2025, 10, 25, 10),
         place="Reservoir", area="Off-campus", going=19, gradient="g3", icon="run",
         description="Eight easy miles around the Reservoir and Comm Ave. Pace groups for everyone."),
    dict(id="e_marathon", title="Marathon Monday cheer", host="c_run", type="Social", start=at(2026, 4, 20, 9), end=at(2026, 4, 20, 14),
         place="Heartbreak Hill", area="Off-campus", going=63, gradient="g5", icon="flame",
         description="Signs, orange slices and a very loud speaker at Heartbreak Hill."),
    dict(id="e_pandas", title="Intro to Pandas workshop", host="c_dss", type="Academic", start=at(2025, 10, 22, 18), end=at(2025, 10, 22, 20),
         place="Fulton 310", area="Middle", going=58, gradient="g2", icon="code",
         description="Bring a laptop and a dataset you’re curious about. Snacks are on us."),
    dict(id="e_kaggle", title="Kaggle build night", host="c_dss", type="Academic", start=at(2025, 10, 29, 18), end=at(2025, 10, 29, 21),
         place="Fulton 310", area="Middle", going=41, gradient="g4", icon="spark",
         description="Teams of 3–4, beginners welcome, and yes there will be a leaderboard."),
    dict(id="e_fenway", title="Guest talk: data at Fenway", host="c_dss", type="Academic", start=at(2025, 11, 5, 18), end=at(2025, 11, 5, 19, 30),
         place="Devlin 101", area="Middle", going=77, gradient="g2", icon="code",
         description="The Red Sox analytics team on how data shapes game day."),
    dict(id="e_photo", title="Fall photo shoot signups", host="c_photo", type="Social", start=at(2025, 10, 23, 17), end=at(2025, 10, 23, 19),
         place="O’Neill steps", area="Middle", going=12, capacity=24, gradient="g4", icon="camera",
         description="Golden-hour portraits on the O’Neill steps. Sign up for a 15-minute slot."),
    dict(id="e_service", title="Service day at Brighton Food Pantry", host="c_service", type="Service", start=at(2025, 10, 25, 10), end=at(2025, 10, 25, 14),
         place="Shuttle from Lower", area="Lower", going=31, gradient="g3", icon="users",
         description="Sort, pack and hand out groceries. Shuttle leaves Lower at 9:40."),
    dict(id="e_pancakes", title="Study break: pancakes", host_user="u_jordan", type="Study", start=at(2025, 10, 22, 21), end=at(2025, 10, 22, 22, 30),
         place="O’Neill Library lobby", area="Middle", going=76, going_ids=["u_amara"], gradient="g5", icon="book",
         description="Free pancakes and a quiet-ish hangout between exams. Bring a friend."),
]

POSTS = [
    dict(id="p_photo", club="c_photo", when=hours_ago(3), body="Fall shoot signups are open, only 12 spots left. Thursday 5pm on the O’Neill steps.",
         media=("g4", "camera"), likes=33, comments=8, officer_post=True, event="e_photo", tags=["Photography"]),
    dict(id="p_run_home", club="c_run", when=hours_ago(1), body="Saturday 9am Reservoir meetup. All paces welcome, first-timers get a free singlet.",
         media=("g3", "run"), likes=54, comments=12, tags=["Running"]),
    dict(id="p_run_pinned", club="c_run", when=hours_ago(1), body="Saturday long run is ON, rain or shine. Meet at the Reservoir gate at 9am, all paces welcome.",
         media=("g3", "run"), likes=54, comments=12, pinned=True, tags=["Running"], feed_hidden=True),
    dict(id="p_maya", user="u_maya", on="c_run", when=days_ago(1),
         body="Marathon Monday cheer squad signups are open. We’re bringing signs, orange slices and a very loud speaker. Who’s in?",
         media=("g5", "flame"), likes=37, comments=9, tags=["Running"]),
    dict(id="p_mateo", user="u_mateo", when=mins_ago(20), body="Anyone up for the Reservoir run at 9? Meeting at the Mods gate.",
         likes=8, comments=3, tags=["Running"]),
    dict(id="p_dss_pinned", club="c_dss", when=hours_ago(2),
         body="Intro to Pandas is this Wednesday, 6pm in Fulton 310. Snacks are on us. Bring a laptop and a dataset you’re curious about.",
         media=("g2", "code"), likes=48, comments=15, pinned=True, event="e_pandas", tags=["CS"]),
    dict(id="p_priya_n", user="u_priya_n", on="c_dss", when=days_ago(1),
         body="Kaggle build night is back on Oct 29. Teams of 3–4, beginners welcome, and yes there will be a leaderboard.",
         media=("g4", "spark"), likes=33, comments=8, tags=["CS"]),
    dict(id="p_music", club="c_music", when=hours_ago(4),
         body="Tonight’s Acoustic Night lineup is out: six acts, doors at 7. Come early for the good couches.",
         media=("g1", "music"), likes=41, comments=6, event="e_acoustic", tags=["Live music"]),
    dict(id="p_fans", club="c_fans", when=hours_ago(5), body="Watch party tomorrow at the Mods. $5 gets you in, snacks included.",
         media=("g2", "ball"), likes=22, comments=4, tags=["Sports"]),
]

LISTINGS = [
    dict(id="l_textbook", title="Data Science textbook", price=35, seller="u_jordan", category="Textbooks", spot="Walsh", area="Lower",
         meetup="Walsh lobby", when=mins_ago(2), art=("g5", "book"),
         description="Intro to Data Science, 2nd edition. A few highlights in chapter 3, otherwise like new."),
    dict(id="l_fridge", title="Mini-fridge", price=40, seller="u_sarah", category="Furniture", spot="Lower", area="Lower",
         when=hours_ago(1), art=("g2", "fridge"), badge="Must go Fri", photos=3, saved=["u_jordan"],
         description="Works great, cold in 20 minutes. Selling because I’m graduating. Must go by Friday."),
    dict(id="l_bike", title="Commuter bike + lock", price=90, seller="u_sarah", category="Bikes", spot="Newton", area="Newton",
         meetup="Newton Campus Trinity Chapel lot", when=days_ago(1), art=("g3", "bike"),
         description="Hybrid commuter, recently tuned. Comes with a U-lock and lights."),
    dict(id="l_tickets", title="Game tickets", price=25, suffix="for 2", seller="u_mike", category="Tickets", spot="Lower", area="Lower",
         meetup="Lower lobby (Corcoran Commons)", when=hours_ago(3), art=("g4", "ticket"), saved=["u_jordan"],
         description="Two student-section tickets for Saturday’s game. Can transfer in the app."),
    dict(id="l_boxes", title="Moving boxes", price=0, seller="u_theo", category="Other", spot="Mods", area="Lower",
         meetup="Mods gate", when=hours_ago(5), art=("g6", "bag"), description="About 10 flat-packed boxes. Free, just take them all."),
    dict(id="l_guitar", title="Acoustic guitar", price=60, seller="u_priya_s", category="Other", spot="Upper", area="Upper",
         meetup="Stokes lobby", when=hours_ago(6), art=("g1", "music"), description="Yamaha acoustic with a soft case and spare strings."),
    dict(id="l_notes", title="Econ 1131 notes", price=20, seller="u_jordan", category="Textbooks", spot="O’Neill", area="Middle",
         when=hours_ago(8), art=("g5", "book"), description="Typed, organized notes for Principles of Economics. Every lecture through the midterm."),
    dict(id="l_lamp", title="Desk lamp", price=15, seller="u_mateo", category="Furniture", spot="Walsh", area="Lower",
         meetup="Walsh lobby", when=days_ago(1), art=("g2", "bag"), description="LED desk lamp, three brightness levels."),
    dict(id="l_lamp_sold", title="Desk lamp", price=10, seller="u_sarah", category="Furniture", spot="Lower", area="Lower",
         when=days_ago(14), art=("g5", "bag"), sold=True),
    dict(id="l_speaker_sold", title="Mini speaker", price=10, seller="u_jordan", category="Electronics", spot="Upper", area="Upper",
         when=days_ago(21), art=("g6", "bag"), sold=True),
]

RUN_CHAT = [
    ("u_sam", "Brunch after Saturday’s run? Thinking Eagle’s Deli."),
    ("u_dev", "I’m in."),
    ("u_mateo", "Same, starving already."),
    ("u_kai", "Anyone doing the 8 miler next week?"),
    ("u_mk", "Me! Need a pace buddy around 9 min/mile."),
    ("u_kai", "Perfect, that’s my pace."),
    ("u_theo", "First time coming Saturday, where exactly do we meet?"),
    ("u_sam", "Reservoir gate on Beacon, look for the maroon flags."),
    ("u_theo", "Thanks!"),
    ("u_dev", "Singlets for first-timers are in, grab one Saturday."),
    ("u_mateo", "Do we run if it rains?"),
    ("u_sam", "Light rain yes, thunder no."),
    ("u_maya", "Weather looks fine, we’re on."),
    ("u_maya", "Sat 9am Reservoir, rain or shine"),
]


class Command(BaseCommand):
    help = "Wipe the database and load the Turma demo dataset (spec §9)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--as", dest="as_email", metavar="EMAIL",
            help="Give the demo student's data (Jordan) to this @bc.edu address, so you can sign in "
                 "with Google and see a full app. Example: --as you@bc.edu",
        )
        parser.add_argument("--name", help='Display name for that account, e.g. "Sushant S." (default: Jordan D.)')

    @transaction.atomic
    def handle(self, *args, **options):
        for model in [
            Message, ThreadState, Thread, Rating, ListingPhoto, Listing, PostComment, Post, EventComment, WaitlistEntry,
            RSVP, EventAlert, Event, ClubFile, ClubAlert, JoinRequest, Membership, Club, Notification, EmailLog, Report,
            ConnectionRequestLog, Connection,
        ]:
            model.objects.all().delete()
        User.objects.filter(is_superuser=False).delete()

        users: dict[str, User] = {}
        for uid, name, initials, color, year, major, extra in USERS:
            extra = dict(extra)
            email = extra.pop("email", f"{name.split()[0].lower()}{name.split()[1][0].lower()}{year[-2:]}@bc.edu")
            u = User(
                id=uid, username=email, email=email, name=name, initials=initials, color=color, class_year=year,
                major=major, onboarding_complete=True, created_at=days_ago(40), events_attended=extra.pop("events_attended", 6),
                **extra,
            )
            u.set_unusable_password()
            u.save()
            users[uid] = u

        def conn(a, b, status, created, accepted=None):
            Connection.objects.create(from_user=users[a], to_user=users[b], status=status, created_at=created, accepted_at=accepted)

        conn("u_amara", "u_jordan", "accepted", days_ago(30), days_ago(29))
        conn("u_jordan", "u_mateo", "accepted", days_ago(28), days_ago(28))
        conn("u_priya_s", "u_jordan", "accepted", days_ago(20), days_ago(19))
        conn("u_jordan", "u_sarah", "accepted", at(2025, 10, 2, 12), at(2025, 10, 3, 10))
        conn("u_mike", "u_jordan", "accepted", days_ago(10), days_ago(9))
        conn("u_dana", "u_jordan", "pending", mins_ago(5))
        conn("u_theo", "u_jordan", "pending", hours_ago(1))
        conn("u_jordan", "u_nora", "pending", days_ago(2))
        # Dana has 2 mutual friends with Jordan; a few other links make suggestions realistic.
        conn("u_dana", "u_amara", "accepted", days_ago(50), days_ago(50))
        conn("u_mateo", "u_dana", "accepted", days_ago(45), days_ago(44))
        conn("u_amara", "u_priya_s", "accepted", days_ago(35), days_ago(35))
        conn("u_mateo", "u_theo", "accepted", days_ago(33), days_ago(32))
        conn("u_kai", "u_mk", "accepted", days_ago(60), days_ago(60))

        clubs: dict[str, Club] = {}
        for c in CLUBS:
            c = dict(c)
            members = c.pop("members")
            clubs[c["id"]] = Club.objects.create(
                verified=True, status="approved", created_at=days_ago(400), member_count_base=members, **c,
            )
        for uid, cid, role, title in MEMBERSHIPS:
            Membership.objects.create(user=users[uid], club=clubs[cid], role=role, title=title, joined_at=days_ago(30))
            ClubAlert.objects.create(user=users[uid], club=clubs[cid])
        # Displayed members = base + memberships, so the base excludes seeded members.
        for club in clubs.values():
            club.member_count_base -= club.memberships.count()
            club.save(update_fields=["member_count_base"])
        ClubFile.objects.create(club=clubs["c_run"], name="Fall race calendar.pdf", size_label="120 KB", uploaded_by=users["u_maya"])
        ClubFile.objects.create(club=clubs["c_dss"], name="Intro to Pandas slides.pdf", size_label="2.1 MB", uploaded_by=users["u_priya_n"])

        events: dict[str, Event] = {}
        for e in EVENTS:
            e = dict(e)
            going_ids = e.pop("going_ids", [])
            host = e.pop("host", None)
            host_user = e.pop("host_user", None)
            ev = Event.objects.create(
                id=e.pop("id"), host_club=clubs[host] if host else None, host_user=users[host_user] if host_user else None,
                going_count_base=e.pop("going"), interested_count_base=e.pop("interested", 0),
                price=Decimal(e.pop("price", 0)), created_at=days_ago(10), **e,
            )
            for i, uid in enumerate(going_ids):
                RSVP.objects.create(event=ev, user=users[uid], created_at=hours_ago(20 + i))
            events[ev.pk] = ev
        EventComment.objects.create(event=events["e_acoustic"], author_user=users["u_priya_s"], text="Do I need my BC ID?", created_at=hours_ago(3))
        EventComment.objects.create(event=events["e_acoustic"], author_club=clubs["c_music"], text="Yes, bring your BC ID.", created_at=hours_ago(2))
        events["e_acoustic"].reminded.add(users["u_jordan"])

        for p in POSTS:
            gradient, icon = p.get("media", ("", ""))
            club_author = clubs[p["club"]] if "club" in p else None
            on = clubs[p.get("on") or p.get("club")] if (p.get("on") or p.get("club")) else None
            post = Post.objects.create(
                id=p["id"], author_club=club_author, author_user=users[p["user"]] if "user" in p else None, club=on,
                body=p["body"], media_gradient=gradient, media_icon=icon, interest_tags=p.get("tags", []),
                event=events.get(p.get("event", "")), officer_post=p.get("officer_post", False), pinned=p.get("pinned", False),
                feed_hidden=p.get("feed_hidden", False), like_count_base=p["likes"], comment_count_base=p["comments"],
                created_at=p["when"],
            )
            if on:
                post.club_tags.add(on)
        PostComment.objects.create(post=Post.objects.get(pk="p_mateo"), author=users["u_theo"], text="I’m in, see you at the gate.", created_at=mins_ago(12))

        listings: dict[str, Listing] = {}
        for item in LISTINGS:
            gradient, icon = item["art"]
            lst = Listing.objects.create(
                id=item["id"], seller=users[item["seller"]], title=item["title"], price=Decimal(item["price"]),
                price_suffix=item.get("suffix", ""), category=item["category"],
                description=item.get("description", f"{item['title']} in good condition. Message me with any questions."),
                spot=item["spot"], area=item["area"], meetup_spot=item.get("meetup", "O’Neill Library lobby"),
                gradient=gradient, icon=icon, photo_count=item.get("photos", 1), badge=item.get("badge", ""),
                status="sold" if item.get("sold") else "available", created_at=item["when"],
            )
            for uid in item.get("saved", []):
                lst.saved_by.add(users[uid])
            listings[lst.pk] = lst

        def thread(tid, kind, people=(), **kw):
            t = Thread.objects.create(id=tid, kind=kind, created_at=days_ago(5), **kw)
            if people:
                t.participants.add(*[users[p] for p in people])
            return t

        def read(t, uid, when):
            ThreadState.objects.update_or_create(thread=t, user=users[uid], defaults={"last_read_at": when})

        def msg(t, uid, text, when):
            Message.objects.create(thread=t, sender=users[uid], text=text, created_at=when)

        t = thread("t_mateo", "dm", ["u_jordan", "u_mateo"])
        msg(t, "u_mateo", "Running tomorrow before class?", mins_ago(25))
        read(t, "u_jordan", mins_ago(60))

        t = thread("t_sarah", "market", ["u_jordan", "u_sarah"], listing=listings["l_fridge"])
        msg(t, "u_jordan", "Hi! Still available? Can meet at O’Neill?", hours_ago(26))
        msg(t, "u_sarah", "Is pickup Friday possible?", hours_ago(25))
        msg(t, "u_jordan", "Yes! O’Neill lobby at 5pm?", hours_ago(24))
        msg(t, "u_sarah", "Perfect, see you then.", mins_ago(30))
        msg(t, "u_sarah", "See you at O’Neill at 5", mins_ago(10))
        read(t, "u_jordan", mins_ago(20))

        t = thread("t_run", "club", club=clubs["c_run"], name="Running Club chat")
        for i, (uid, text) in enumerate(RUN_CHAT):
            msg(t, uid, text, mins_ago(240 - i * 15))
        read(t, "u_jordan", hours_ago(5))

        t = thread("t_mike", "market", ["u_jordan", "u_mike"], listing=listings["l_textbook"])
        msg(t, "u_mike", "Is the textbook still available?", hours_ago(3))
        msg(t, "u_jordan", "Yes! Can meet at Walsh lobby tomorrow at 4?", mins_ago(170))
        msg(t, "u_mike", "Sounds good, see you at Walsh", mins_ago(160))
        read(t, "u_jordan", mins_ago(1))

        t = thread("t_photo", "club", club=clubs["c_photo"], name="Photography Club chat")
        msg(t, "u_sarah", "Shoot signups open, 12 spots", hours_ago(3))
        read(t, "u_jordan", mins_ago(1))

        t = thread("t_dss", "club", club=clubs["c_dss"], name="Data Science Society chat")
        msg(t, "u_leo", "Pandas notebook is up in Club files", days_ago(2))
        read(t, "u_jordan", mins_ago(1))

        jordan = users["u_jordan"]
        n = [
            ("connection_request", "Dana L. sent you a connection request", "Connections", "/connections", "u_dana", None, None, False, mins_ago(5)),
            ("message", "Sarah: “See you at O’Neill at 5”", "Market message", "/messages/t_sarah", "u_sarah", None, "t_sarah", False, mins_ago(10)),
            ("rsvp_to_your_event", "Amara K. is going to Study break: pancakes", "RSVP to your event", "/events/e_pancakes", "u_amara", None, None, False, mins_ago(30)),
            ("event_reminder", "Acoustic Night starts at 7pm", "Event reminder", "/events/e_acoustic", None, None, None, False, hours_ago(2)),
            ("club_update", "Running Club posted 3 updates", "Club", "/clubs/c_run", None, "c_run", None, True, hours_ago(26)),
        ]
        for kind, text, meta, href, actor, club, tid, done, when in n:
            Notification.objects.create(
                user=jordan, kind=kind, text=text, meta=meta, href=href, actor=users.get(actor or ""),
                club=clubs.get(club or ""), thread_id=tid, seen=done, read=done, created_at=when,
            )

        if options.get("as_email"):
            from django.core.management.base import CommandError

            email = options["as_email"].strip().lower()
            if not email.endswith("@bc.edu"):
                raise CommandError("--as must be an @bc.edu address (only BC accounts can sign in).")
            jordan.email = jordan.username = email
            if options.get("name"):
                parts = options["name"].split()
                jordan.name = options["name"]
                jordan.initials = "".join(p[0] for p in parts[:2]).upper()
            jordan.save()
            self.stdout.write(f"Demo student is now {jordan.name} <{email}>. Sign in with that Google account.")

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {User.objects.count()} users, {Club.objects.count()} clubs, {Event.objects.count()} events, "
            f"{Post.objects.count()} posts, {Listing.objects.count()} listings, {Thread.objects.count()} threads."
        ))
