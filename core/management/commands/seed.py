"""Optional demo data for student profiles, feed, conversations and clubs.

This command resets demo data. Never run it against a database you want to keep.
"""
import random
from datetime import datetime, time, timedelta
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.files.base import ContentFile
from django.db import transaction
from accounts.models import User, Connection, ConnectionRequestLog, EmailLog, Notification, Report
from clubs.models import Announcement, Club, JoinRequest, Membership, MembershipSpell
from clubs.services import color_for, initials_for
from core.clock import DEMO_START, ET, now
from events.models import RSVP, Event, WaitlistEntry
from feed.models import Post, PostComment
from market.demo import demo_png
from market.models import Listing, ListingPhoto
from messaging.models import Thread, ThreadState, Message

def _anchor():
    """Seed "now": the demo clock's fixed start, or the real time (to the minute) with the real
    clock, so seeded events are always upcoming or recently past whenever you seed."""
    if settings.DEMO_CLOCK:
        return DEMO_START
    return now().replace(second=0, microsecond=0)


T0 = _anchor()

def mins_ago(minutes):
    return T0 - timedelta(minutes=minutes)

def hours_ago(hours):
    return mins_ago(hours * 60)

def days_ago(days):
    return mins_ago(days * 1440)

def on_day(offset, hour, minute=0):
    """`hour:minute` Boston time, `offset` days from T0's date (negative = in the past)."""
    day = T0.astimezone(ET).date() + timedelta(days=offset)
    return datetime.combine(day, time(hour, minute), tzinfo=ET)

USERS = [
    # id, name, initials, color, year, major, extra
    ("u_jordan", "Jordan D.", "JD", "", "2029", "Computer Science", dict(
        minor="Economics", email="jdoe27@bc.edu", bio="Freshman looking for running buddies and an Econ study group.",
        interests=["Running", "Music", "Coding"])),
    ("u_amara", "Amara K.", "AK", "c2", "2029", "Computer Science", dict(
        bio="CS ’29. Usually at Fulton with too much coffee.", interests=["Coding", "AI"], gradient="g2")),
    ("u_mateo", "Mateo J.", "MJ", "c3", "2029", "Economics", dict(
        bio="Reservoir loops before class. Always down for a run.", interests=["Running", "Finance"], gradient="g3")),
    ("u_priya_s", "Priya S.", "PS", "c5", "2029", "Undeclared", dict(
        bio="Still deciding on a major. Front row at every show.", interests=["Music", "Coding"], gradient="g4")),
    ("u_sarah", "Sarah K.", "SK", "c5", "2026", "Communication", dict(
        bio="Senior, photographer, selling everything before graduation.", interests=["Photography"], reply_minutes=60, gradient="g4")),
    ("u_mike", "Mike T.", "MT", "c4", "2027", "Finance", dict(
        bio="Game days and spreadsheets.", interests=["Sports", "Finance"], reply_minutes=120, gradient="g5")),
    ("u_dana", "Dana L.", "DL", "c4", "2028", "Economics", dict(
        bio="Econ and a little bit of everything else.", interests=["Finance", "Entrepreneurship"],
        privacy_bio_interests="connections", gradient="g5")),
    ("u_theo", "Theo B.", "TB", "c3", "2029", "Biology", dict(
        bio="Pre-med, slow runner, fast eater.", interests=["Running", "Medicine"], gradient="g3")),
    ("u_nora", "Nora W.", "NW", "c2", "2027", "English", dict(
        bio="Theatre kid in an English major’s body.", interests=["Theater"], gradient="g2")),
    ("u_kai", "Kai R.", "KR", "c5", "2028", "Mathematics", dict(
        bio="Math, miles and photos of both.", interests=["Running", "AI", "Photography"], gradient="g4")),
    ("u_maya", "Maya R.", "MR", "c5", "2026", "Nursing", dict(interests=["Running"], bio="Running Club president. Ask me about Marathon Monday.")),
    ("u_dev", "Dev P.", "DP", "c2", "2027", "Finance", dict(interests=["Running", "Finance"], bio="Treasurer by day, tempo runs by night.")),
    ("u_sam", "Sam O.", "SO", "c4", "2026", "History", dict(interests=["Running"], bio="Social chair. I plan the post-run brunches.")),
    ("u_priya_n", "Priya N.", "PN", "c5", "2026", "Computer Science", dict(interests=["Coding", "AI"], bio="DSS president. Pandas evangelist.")),
    ("u_leo", "Leo K.", "LK", "c3", "2027", "Mathematics", dict(interests=["AI"], bio="Events lead at DSS.")),
    ("u_ana", "Ana G.", "AG", "c4", "2026", "Economics", dict(interests=["Finance", "AI"], bio="DSS treasurer.")),
    ("u_mk", "Mia K.", "MK", "c3", "2028", "Psychology", dict(interests=["Running", "AI"], bio="Psych major who runs and codes.")),
    ("u_lp", "Lucas P.", "LP", "c5", "2027", "Physics", dict(interests=["Coding", "AI"], bio="Physics, mostly simulations.")),
]

# id, name, category, privacy, meets, description, president, officers [(id, title)], members, waiting, announcements
# Spec §9.6. (id, title, price, suffix, seller, category, meetup spot, posted, photos, description, sold_to)
# sold_to: None = available, "" = sold to someone not on Turma, else the buyer's id.
LISTINGS = [
    ("l_textbook", "Data Science textbook", "35", "", "u_jordan", "Textbooks", "Walsh lobby", mins_ago(2), 2,
     "Intro to Data Science, 3rd edition. A few highlights in chapters 1–4, otherwise clean.", None),
    ("l_fridge", "Mini-fridge", "40", "", "u_sarah", "Furniture", "O’Neill Library lobby", hours_ago(1), 3,
     "Works great, cold in 20 minutes. Selling because I’m graduating. Must go by Friday.", None),
    ("l_tickets", "Game tickets", "25", "for 2", "u_mike", "Tickets", "Lower lobby (Corcoran Commons)", hours_ago(3), 1,
     "Two seats together for this weekend’s home game. Can’t make it anymore.", None),
    ("l_boxes", "Moving boxes", "0", "", "u_theo", "Other", "Mods gate", hours_ago(5), 1,
     "About a dozen boxes, flattened. Free, just come grab them.", None),
    ("l_guitar", "Acoustic guitar", "60", "", "u_priya_s", "Other", "Stokes lobby", hours_ago(6), 2,
     "Beginner acoustic, new strings, comes with a soft case and a tuner.", None),
    ("l_notes", "Econ 1131 notes", "20", "", "u_jordan", "Textbooks", "O’Neill Library lobby", hours_ago(8), 1,
     "Typed and organized notes for the whole semester, printed and bound.", None),
    ("l_bike", "Commuter bike + lock", "90", "", "u_sarah", "Bikes", "Newton Campus Trinity Chapel lot", days_ago(1), 2,
     "Hybrid bike, fits about 5'4\" to 5'10\". U-lock and key included.", None),
    ("l_lamp", "Desk lamp", "15", "", "u_mateo", "Furniture", "Walsh lobby", days_ago(1), 1,
     "LED desk lamp with three brightness levels and a USB port.", None),
    ("l_lamp_sold", "Desk lamp", "10", "", "u_sarah", "Furniture", "Lower lobby (Corcoran Commons)", days_ago(14), 1,
     "Small clip-on lamp, warm light.", "u_jordan"),
    ("l_speaker_sold", "Mini speaker", "10", "", "u_jordan", "Electronics", "Fulton Hall lobby", days_ago(21), 1,
     "Bluetooth speaker, about 8 hours of battery.", ""),
]

CLUBS = [
    ("c_film", "Heights Film Society", "Arts & creativity", "open", "Thursdays 7pm, Devlin 008",
     "We watch one film a week and make a short film every semester. No experience needed, just opinions.",
     "u_maya", [("u_sam", "Treasurer")], ["u_jordan", "u_kai", "u_mateo"], [],
     [("u_maya", "First screening of the semester is Thursday: Paris, Texas. Bring snacks, we have the room until 10.", days_ago(2))]),
    ("c_run", "BC Running Club", "Sports & fitness", "open", "Mon, Wed, Fri 6:30am, Plex steps",
     "Easy group runs around the reservoir three mornings a week. Every pace is welcome and nobody gets left behind.",
     "u_mateo", [("u_jordan", "Route planner")], ["u_theo", "u_dana", "u_amara"], [],
     [("u_jordan", "Friday’s run is the long loop, about 5 miles. Meet at the Plex steps at 6:30.", hours_ago(20)),
      ("u_mateo", "Welcome to everyone who signed up at the activities fair!", days_ago(9))]),
    ("c_code", "Eagle Coders", "Tech & science", "request", "Tuesdays 6pm, 245 Beacon St, room 105",
     "Weekly build nights for students who want to ship real projects. Bring a laptop and an idea, or join someone else’s team.",
     "u_jordan", [("u_priya_s", "Workshops lead")], ["u_amara", "u_mike"], ["u_theo", "u_nora"],
     [("u_priya_s", "Git workshop next Tuesday. If you’ve never made a pull request, this one is for you.", days_ago(1))]),
    ("c_wics", "Women in Computer Science", "Tech & science", "request", "Every other Wednesday 6pm, Fulton 511",
     "Workshops, mentoring and a supportive community for women and non-binary students in computer science.",
     "u_priya_s", [], ["u_amara", "u_sarah"], [], []),
    ("c_service", "Saturday Service Corps", "Service & community", "open", "Saturdays 9am, meet at Corcoran Commons",
     "Weekend volunteering around Boston: food banks, park cleanups and tutoring. Sign up for the Saturdays that work for you.",
     "u_ana", [], ["u_leo", "u_priya_n"], [], []),
    ("c_chess", "Chess Club", "Games & fandom", "open", "Sundays 2pm, O’Neill Library lobby",
     "Casual games, puzzles and the occasional tournament. All levels, boards provided.",
     "u_leo", [], ["u_kai"], [], []),
]


class Command(BaseCommand):
    help = "Reset and load optional demo profiles, student posts, events and a direct conversation."

    def add_arguments(self, parser):
        parser.add_argument("--as", dest="as_email", metavar="EMAIL")
        parser.add_argument("--name", help="Display name for the demo account")

    @transaction.atomic
    def handle(self, *args, **options):
        if options.get("as_email") and not options["as_email"].strip().lower().endswith("@bc.edu"):
            raise CommandError("--as must be an @bc.edu address (only BC accounts can sign in).")
        for p in ListingPhoto.objects.all():  # old demo/uploaded photo files go with their rows
            p.image.delete(save=False)
        for model in (Listing, WaitlistEntry, RSVP, Event, Message, ThreadState, Thread, PostComment, Post, Notification, EmailLog,
                      Report, ConnectionRequestLog, Connection, Club):
            model.objects.all().delete()
        User.objects.filter(is_superuser=False).delete()
        users = {}
        for uid, name, initials, color, year, major, extra in USERS:
            extra = dict(extra)
            email = extra.pop("email", f"{name.split()[0].lower()}{name.split()[1][0].lower()}{year[-2:]}@bc.edu")
            user = User(id=uid, username=email, email=email, name=name, initials=initials,
                color=color, class_year=year, major=major, onboarding_complete=True,
                # Demo students count as having signed in, so Connections people search (which only
                # lists students who have signed in) can find them.
                created_at=days_ago(40), last_login=days_ago(1), **extra)
            user.set_unusable_password()
            user.save()
            users[uid] = user

        def conn(a, b, status, created, accepted=None):
            Connection.objects.create(from_user=users[a], to_user=users[b], status=status, created_at=created, accepted_at=accepted)

        conn("u_amara", "u_jordan", "accepted", days_ago(30), days_ago(29))
        conn("u_jordan", "u_mateo", "accepted", days_ago(28), days_ago(28))
        conn("u_priya_s", "u_jordan", "accepted", days_ago(20), days_ago(19))
        conn("u_jordan", "u_sarah", "accepted", on_day(-15, 12), on_day(-14, 10))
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


        post = Post.objects.create(id="p_mateo", author_user=users["u_mateo"],
            body="Anyone up for a run before class?", interest_tags=["Running"], created_at=mins_ago(30))
        PostComment.objects.create(post=post, author=users["u_theo"], text="I’m in, see you at the gate.", created_at=mins_ago(12))
        Post.objects.create(id="p_amara", author_user=users["u_amara"], body="Looking for a study partner.",
            interest_tags=["Coding", "AI"], created_at=hours_ago(1))
        # Events, dated from T0 (on the demo clock: the tempo run is Sat Oct 18, 2025). The tempo run
        # is posted by Mateo as BC Running Club (he's its president).
        def event(eid, creator, title, start, hours, location, tags, **extra):
            extra.setdefault("created_at", min(days_ago(3), start - timedelta(days=7)))
            return Event.objects.create(id=eid, created_by=users[creator], title=title, start=start,
                end=start + timedelta(hours=hours), location=location, interest_tags=tags, **extra)

        def going(ev, *uids):
            for uid in uids:
                RSVP.objects.create(event=ev, user=users[uid], created_at=min(days_ago(1), ev.start - timedelta(days=1)))

        run = event("e_tempo_run", "u_mateo", "Morning tempo run", on_day(1, 9), 1.5,
            "Gasson Hall steps", ["Running", "Fitness"], description="Easy 5 miles around the reservoir.",
            host_club_id="c_run")
        hack = event("e_mini_hack", "u_priya_n", "Mini hackathon: AI for campus", on_day(5, 18), 4,
            "O'Neill Library, 3rd floor", ["Coding", "AI"], capacity=3, price_note="Pizza provided",
            description="Teams of two, three-hour build, short demos at the end.")
        event("e_game_night", "u_mateo", "Board game night", on_day(7, 20), 3,
            "Mateo's room, Walsh Hall", ["Board Games", "Social Events"], visibility="connections")
        going(run, "u_jordan", "u_mk")
        going(hack, "u_amara", "u_leo", "u_lp")
        WaitlistEntry.objects.create(event=hack, user=users["u_kai"], created_at=hours_ago(5))
        # Also on the tempo run's day, without Jordan (the Calendar's "Also happening").
        event("e_farmers_market", "u_ana", "Farmers market on the Quad", on_day(1, 11), 3,
            "O'Neill Plaza", ["Food & Cooking"], description="Local farms, cider donuts and live acoustic sets.")
        event("e_film_night", "u_maya", "Members screening: Paris, Texas", on_day(1, 19), 2.5,
            "Devlin 008", ["Art", "Social Events"], visibility="members", host_club_id="c_film",
            description="Members-only screening with a short discussion after.")
        # Recently over (the "Past" views keep these for 30 days).
        open_mic = event("e_open_mic", "u_priya_s", "Open mic night", on_day(-3, 20), 2,
            "Hillside Cafe", ["Music"], description="Sign up at the door. Five minutes each.")
        going(open_mic, "u_jordan", "u_amara")
        event("e_chess_blitz", "u_leo", "Blitz chess tournament", on_day(-3, 14), 2,
            "O'Neill Library lobby", ["Board Games"], host_club_id="c_chess")
        git = event("e_git_workshop", "u_jordan", "Intro to Git workshop", on_day(-6, 18), 1.5,
            "245 Beacon St, room 105", ["Coding"], host_club_id="c_code",
            description="Your first pull request, start to finish.")
        going(git, "u_amara", "u_mike")
        loop = event("e_reservoir_loop", "u_mateo", "Reservoir long loop", on_day(-12, 9), 2,
            "Plex steps", ["Running"], host_club_id="c_run")
        going(loop, "u_jordan", "u_theo", "u_kai")
        # Ended more than 30 days ago: kept for analytics, hidden from the Past lists and calendar.
        bbq = event("e_welcome_bbq", "u_sam", "Welcome back BBQ", on_day(-40, 12), 2,
            "Stokes Lawn", ["Food & Cooking", "Social Events"])
        going(bbq, "u_jordan")

        thread = Thread.objects.create(id="t_mateo", kind="dm", connection_established=True, dm_key="u_jordan|u_mateo", created_at=days_ago(5))
        thread.participants.add(users["u_jordan"], users["u_mateo"])
        Message.objects.create(thread=thread, sender=users["u_mateo"], text="Running tomorrow before class?", created_at=mins_ago(25))
        ThreadState.objects.create(thread=thread, user=users["u_jordan"], last_read_at=mins_ago(60))
        self.seed_clubs(users)
        self.seed_history(users)
        self.seed_listings(users)
        jordan = users["u_jordan"]
        Notification.objects.create(user=jordan, kind="connection_request", text="Dana L. sent you a connection request",
            meta="Connections", href="/connections", actor=users["u_dana"], created_at=mins_ago(5))
        if options.get("as_email"):
            jordan.email = jordan.username = options["as_email"].strip().lower()
            if options.get("name"):
                jordan.name = options["name"]
                jordan.initials = "".join(part[0] for part in jordan.name.split()[:2]).upper()
            jordan.save()
            self.stdout.write(f"Demo student is now {jordan.name} <{jordan.email}>.")
        self.stdout.write(self.style.SUCCESS(
            f"Seeded {User.objects.count()} users, {Post.objects.count()} student posts, {Event.objects.count()} events, "
            f"{Thread.objects.count()} threads, {Club.objects.count()} clubs."))

    def seed_clubs(self, users):
        """Jordan (the demo student) runs Eagle Coders, is an officer of the Running Club and a member
        of the Film Society, so every club role can be shown from one account."""
        for cid, name, category, privacy, meets, description, president, officers, members, waiting, news in CLUBS:
            club = Club.objects.create(id=cid, name=name, initials=initials_for(name), color=color_for(name),
                category=category, privacy=privacy, meets=meets, description=description,
                created_by=users[president], created_at=days_ago(90))
            Membership.objects.create(club=club, user=users[president], role="president", joined_at=days_ago(90))
            for i, (uid, title) in enumerate(officers):
                Membership.objects.create(club=club, user=users[uid], role="officer", title=title, joined_at=days_ago(80 - i))
            for i, uid in enumerate(members):
                Membership.objects.create(club=club, user=users[uid], joined_at=days_ago(30 - i))
            for i, uid in enumerate(waiting):
                JoinRequest.objects.create(club=club, user=users[uid], created_at=hours_ago(3 + i))
            for author, text, when in news:
                Announcement.objects.create(club=club, author=users[author], text=text, created_at=when)

    def seed_history(self, users):
        """A year of past activity for the dashboards (/dashboard, /clubs/<id>/insights): club and
        personal events with RSVPs, and former members who have since left. Everything ended at
        least 35 days before T0, so the Past lists and the calendar (30 days) never show it, and the
        rest of the seed reads as before. Deterministic: the same data every time."""
        rng = random.Random(3356)
        everyone = list(users)
        members = {cid: set(Membership.objects.filter(club_id=cid).values_list("user_id", flat=True))
                   for cid in Club.objects.values_list("pk", flat=True)}
        # club, who posts, location, every how many days, (title, tags) to cycle through
        plans = [
            ("c_code", ["u_jordan", "u_priya_s"], "245 Beacon St, room 105", 24, [
                ("Intro to Python night", ["Coding"]), ("Build a personal site", ["Coding", "Art"]),
                ("AI study group", ["AI", "Coding"]), ("Hack night", ["Coding", "Social Events"]),
                ("Resume and GitHub review", ["Coding", "Entrepreneurship"])]),
            ("c_run", ["u_mateo", "u_jordan"], "Plex steps", 14, [
                ("Reservoir loop", ["Running"]), ("Track workout", ["Running", "Fitness"]),
                ("Long run and brunch", ["Running", "Food & Cooking"]), ("Trail run trip", ["Running", "Outdoors"])]),
            ("c_film", ["u_maya", "u_sam"], "Devlin 008", 21, [
                ("Classics night", ["Art", "Social Events"]), ("Short film workshop", ["Art", "Photography"]),
                ("Horror marathon", ["Social Events"])]),
            ("c_service", ["u_ana"], "Corcoran Commons", 30, [
                ("Food pantry shift", ["Volunteering"]), ("Park cleanup", ["Volunteering", "Environment"])]),
            ("c_chess", ["u_leo"], "O’Neill Library lobby", 28, [
                ("Rapid tournament", ["Board Games"]), ("Openings workshop", ["Board Games", "Education"])]),
        ]
        n = 0
        for cid, hosts, where, every, ideas in plans:
            day, k = -360 + rng.randrange(every), 0
            while day <= -35:
                title, tags = ideas[k % len(ideas)]
                host = hosts[k % len(hosts)]
                start = on_day(day, rng.choice([12, 16, 18, 19]))
                capacity = rng.choice([None, None, 12, 20])
                ev = Event.objects.create(
                    id=f"e_hist_{n}", created_by=users[host], host_club_id=cid, title=title, start=start,
                    end=start + timedelta(hours=2), location=where, interest_tags=tags, capacity=capacity,
                    created_at=start - timedelta(days=10))
                inner = [u for u in members[cid] if u != host]
                outer = [u for u in everyone if u not in members[cid] and u != host]
                guests = set(rng.sample(inner, k=min(len(inner), rng.randint(1, len(inner) or 1))))
                guests |= set(rng.sample(outer, k=rng.randint(0, 1 + (360 + day) // 90)))  # more new faces lately
                if capacity:
                    guests = set(list(guests)[:capacity])
                for uid in guests:
                    RSVP.objects.create(event=ev, user=users[uid],
                                        created_at=start - timedelta(days=rng.randint(0, 9), hours=rng.randint(1, 20)))
                day, k, n = day + every + rng.randrange(-3, 4), k + 1, n + 1
        # Personal events Jordan hosted, and a few by others that Jordan went to.
        personal = [("u_jordan", "Econ study group", ["Education"], [-300, -210, -150, -95, -50]),
                    ("u_sam", "Rooftop party", ["Parties", "Social Events"], [-280, -180, -70]),
                    ("u_dana", "Cooking night", ["Food & Cooking"], [-240, -120, -45])]
        for host, title, tags, days in personal:
            for day in days:
                start = on_day(day, 19)
                ev = Event.objects.create(id=f"e_hist_{n}", created_by=users[host], title=title, start=start,
                                          end=start + timedelta(hours=2), location="O’Neill Library, room 211",
                                          interest_tags=tags, created_at=start - timedelta(days=6))
                pool = [u for u in everyone if u != host]
                guests = set(rng.sample(pool, k=rng.randint(2, 7))) | ({"u_jordan"} if host != "u_jordan" else set())
                for uid in guests:
                    RSVP.objects.create(event=ev, user=users[uid], created_at=start - timedelta(days=rng.randint(0, 5)))
                n += 1
        # Current members' history reaches back across the year (leaders first), so the growth chart
        # climbs and their past RSVPs count as members'. Only the history moves: Membership rows (and
        # the "joined" dates the club pages show) keep the dates set in seed_clubs.
        for m in Membership.objects.select_related("club").order_by("club_id", "pk"):
            back = rng.randint(300, 360) if m.role != "member" else rng.randint(40, 330)
            MembershipSpell.objects.filter(club_id=m.club_id, user_id=m.user_id, left_at=None).update(
                joined_at=days_ago(back))
        # Former members: joined and left within the year, so growth shows departures too.
        for cid, uid, joined, left in [("c_code", "u_dev", -320, -130), ("c_code", "u_lp", -250, -60),
                                       ("c_run", "u_mk", -330, -150), ("c_run", "u_sarah", -210, -95),
                                       ("c_run", "u_kai", -190, -40), ("c_film", "u_nora", -280, -100)]:
            MembershipSpell.objects.create(club_id=cid, user=users[uid], joined_at=days_ago(-joined),
                                           left_at=days_ago(-left))

    def seed_listings(self, users):
        """Jordan sells a textbook and notes and has sold a speaker (so the seller view can be demoed),
        and bought Sarah's lamp. Photos are generated color squares (market.demo), not real photos."""
        for lid, title, price, suffix, seller, category, spot, posted, photos, description, sold_to in LISTINGS:
            sold = sold_to is not None
            item = Listing.objects.create(
                id=lid, seller=users[seller], title=title, price=price, price_suffix=suffix, category=category,
                meetup_spot=spot, description=description, created_at=posted, updated_at=posted,
                status="sold" if sold else "available", sold_to=users[sold_to] if sold_to else None,
                sold_at=posted + timedelta(days=3) if sold else None,
            )
            for i in range(photos):
                ListingPhoto.objects.create(
                    listing=item, order=i, image=ContentFile(demo_png(category, shade=i), name=f"{lid}-{i}.png"))
