# Demo data so the site looks like the Turma prototype right after `python manage.py migrate`.
# Dates are relative to the moment you run the migration, so "tonight" is always tonight.

from datetime import timedelta

from django.db import migrations
from django.utils import timezone


def load(apps, schema_editor):
    Interest = apps.get_model("turma", "Interest")
    Student = apps.get_model("turma", "Student")
    Connection = apps.get_model("turma", "Connection")
    Club = apps.get_model("turma", "Club")
    Membership = apps.get_model("turma", "Membership")
    Event = apps.get_model("turma", "Event")
    EventComment = apps.get_model("turma", "EventComment")
    Post = apps.get_model("turma", "Post")
    Listing = apps.get_model("turma", "Listing")
    Thread = apps.get_model("turma", "Thread")
    Message = apps.get_model("turma", "Message")
    Notification = apps.get_model("turma", "Notification")
    NotificationSettings = apps.get_model("turma", "NotificationSettings")

    now = timezone.localtime()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def at(days, hour, minute=0):
        return today + timedelta(days=days, hours=hour, minutes=minute)

    def ago(**kw):
        return timezone.now() - timedelta(**kw)

    # Interests
    I = {}
    for name, icon in [("Live music", "music"), ("Running", "run"), ("CS", "code"), ("Theatre", ""),
                       ("Service", "users"), ("Ski", ""), ("Finance", ""), ("Photography", "camera"),
                       ("Pre-med", ""), ("Intramurals", "ball"), ("Entrepreneurship", "spark")]:
        I[name] = Interest.objects.create(name=name, icon=icon)

    # Students ("you" is Jordan)
    S = {}
    people = [
        ("Jordan", "D", "2029", "Computer Science", "", "Economics", "", dict(is_current=True, events_attended=14,
         bio="Freshman looking for running buddies and an Econ study group.", email="jdoe27@bc.edu"), ["Running", "Live music", "CS"]),
        ("Amara", "K", "2029", "Computer Science", "", "", "c2", {}, ["CS", "Live music"]),
        ("Mateo", "J", "2029", "Economics", "", "", "c3", {"bio": "Reservoir loops before 8am."}, ["Running", "Intramurals"]),
        ("Priya", "S", "2029", "Undeclared", "", "", "c5", {}, ["Live music", "CS"]),
        ("Sarah", "K", "2026", "Communication", "", "", "c5", dict(sales=12, rating="4.9", bio="Graduating in May, selling everything."), ["Photography"]),
        ("Mike", "T", "2027", "Finance", "", "", "c4", dict(sales=5, rating="4.7"), ["Finance"]),
        ("Dana", "L", "2028", "Economics", "", "", "c4", {}, ["Finance", "Service"]),
        ("Theo", "B", "2029", "Biology", "", "", "c3", {}, ["Running", "Pre-med"]),
        ("Nora", "W", "2027", "English", "", "", "c2", {}, ["Theatre"]),
        ("Kai", "R", "2028", "Mathematics", "", "", "c5", {}, ["CS", "Ski"]),
        ("Lena", "P", "2027", "Studio Art", "", "", "c2", {}, ["Photography"]),
        ("Omar", "S", "2029", "Economics", "", "", "c3", {}, ["Running", "Entrepreneurship"]),
        ("Priya", "N", "2026", "Computer Science", "Mathematics", "", "c5", {}, ["CS"]),
        ("Leo", "K", "2027", "Computer Science", "", "", "c3", {}, ["CS"]),
        ("Ana", "G", "2026", "Economics", "", "Data Science", "c4", {}, ["Finance", "CS"]),
    ]
    for first, last, year, major, major2, minor, color, extra, interests in people:
        s = Student.objects.create(first_name=first, last_initial=last, class_year=year, major=major,
                                   second_major=major2, minor=minor, color=color, **extra)
        s.interests.set([I[n] for n in interests])
        S[first + last] = s
    me = S["JordanD"]

    # Connections
    for other in ["AmaraK", "MateoJ", "PriyaS", "SarahK", "MikeT"]:
        Connection.objects.create(from_student=me, to_student=S[other], accepted=True)
    Connection.objects.create(from_student=S["DanaL"], to_student=me)
    Connection.objects.create(from_student=S["TheoB"], to_student=me)
    Connection.objects.create(from_student=me, to_student=S["NoraW"])
    Connection.objects.filter(to_student=S["NoraW"]).update(created_at=ago(days=2))

    # Clubs
    C = {}
    clubs = [
        ("run", "BC Running Club", "RC", "Sports", "c3", "g3", "run", 210, True,
         "All paces welcome. We run the Reservoir every Saturday and do a long run on Sundays when the weather plays nice.",
         "The Reservoir", "Sat 9am · Reservoir", "@bcrunning"),
        ("ds", "Data Science Society", "DS", "Academic", "c2", "g2", "code", 305, True,
         "Workshops, speaker nights and build weekends for anyone curious about data, from first-time coders to grad students. Come as you are, we’ll bring the snacks.",
         "Fulton Hall", "Wed 6pm · Fulton 310", "@bcdatasci"),
        ("photo", "Photography Club", "PC", "Arts", "c4", "g4", "camera", 95, True,
         "Shoots around campus and Boston every week. Loaner cameras available.", "O’Neill steps", "Thursdays 5pm", "@bcphoto"),
        ("music", "Music Club", "MC", "Arts", "c2", "g1", "music", 150, True,
         "Open mics, acoustic nights and jam sessions for every skill level.", "The Rat", "Fridays", "@bcmusic"),
        ("service", "Service Club", "SC", "Service", "c3", "g3", "users", 80, False,
         "Weekly volunteering around Boston. Shuttles leave from Lower.", "Lower Campus", "Saturdays", ""),
        ("fans", "Athletics Fan Club", "AF", "Social", "", "g2", "ball", 300, False,
         "Watch parties, tailgates and the loudest section at Alumni.", "Mods", "Game days", ""),
        ("late", "Late Night Crew", "LN", "Social", "c4", "g5", "book", 40, False,
         "Study breaks with free food during exams.", "O’Neill Library", "Exam weeks", ""),
    ]
    for key, name, ini, cat, color, grad, icon, base, verified, desc, loc, meets, contact in clubs:
        C[key] = Club.objects.create(name=name, initials=ini, category=cat, color=color, gradient=grad, icon=icon,
                                     base_members=base, verified=verified, description=desc, location=loc,
                                     meets=meets, contact=contact)
    for club, student, role, title in [
        ("run", "JordanD", "officer", "Captain"), ("run", "MateoJ", "member", ""), ("run", "TheoB", "member", ""),
        ("run", "OmarS", "member", ""),
        ("ds", "PriyaN", "officer", "President"), ("ds", "LeoK", "officer", "Events lead"), ("ds", "AnaG", "officer", "Treasurer"),
        ("ds", "JordanD", "member", ""), ("ds", "AmaraK", "member", ""), ("ds", "KaiR", "member", ""),
        ("photo", "LenaP", "officer", "President"), ("photo", "JordanD", "member", ""), ("photo", "SarahK", "member", ""),
        ("music", "PriyaS", "member", ""), ("music", "AmaraK", "member", ""),
        ("service", "DanaL", "officer", "Coordinator"), ("fans", "MikeT", "member", ""),
    ]:
        Membership.objects.create(club=C[club], student=S[student], role=role, title=title)

    # Events
    sat = (5 - today.weekday()) % 7 or 7
    E = {}
    events = [
        ("acoustic", "Acoustic Night at The Rat", "music", None, "Music", at(0, 19), at(0, 22), "The Rat", "Lower", 0, 39,
         "g1", "music", "Live acoustic sets from BC’s best. Shuttle from Newton at 7:30.", ["JordanD", "AmaraK", "PriyaS"]),
        ("mods", "Mod social · sophomores", None, "MateoJ", "Social", at(0, 20), None, "The Mods", "Mods", 0, 55,
         "g2", "ball", "Burgers, music and lawn games. Bring your BC ID.", ["MateoJ", "AmaraK"]),
        ("pancakes", "Study break: pancakes", "late", None, "Social", at(1, 21), None, "O’Neill Library lobby", "Lower", 0, 76,
         "g5", "book", "Free pancakes and a quiet-ish hangout between exams. Bring a friend.", ["AmaraK"]),
        ("shoot", "Fall photo shoot", "photo", None, "Social", at(2, 17), None, "O’Neill steps", "Lower", 0, 12,
         "g4", "camera", "Golden hour portraits on the O’Neill steps. Only 12 spots, sign up early.", []),
        ("watch", "Watch party vs. Wake Forest", "fans", None, "Sports", at(3, 20), None, "The Mods", "Mods", 5, 120,
         "g3", "ball", "Big screen, snacks and the whole section in maroon and gold.", ["MikeT"]),
        ("tailgate", "Game Day tailgate", "fans", None, "Sports", at(4, 11), None, "Shea Field", "Lower", 0, 1200,
         "g1", "ball", "The biggest tailgate of the fall. Gates open at 11.", []),
        ("fair", "Involvement Fair", None, None, "Social", at(5, 12), at(5, 16), "The Quad", "Upper", 0, 640,
         "g1", "spark", "Every club at BC in one place. Grab free stuff and sign up for anything.", []),
        ("run", "Saturday long run", "run", None, "Sports", at(sat, 9), None, "Chestnut Hill Reservoir", "Off-campus", 0, 50,
         "g5", "run", "All paces welcome, first-timers get a free singlet. Meet at the Mods gate.", ["JordanD", "MateoJ"]),
        ("pandas", "Intro to Pandas workshop", "ds", None, "Academic", at(8, 18), at(8, 20), "Fulton 310", "Lower", 0, 55,
         "g2", "code", "Bring a laptop and a dataset you’re curious about. Snacks on us.", ["AmaraK"]),
        ("service", "Service day at Brighton Food Pantry", "service", None, "Service", at(11, 10), None, "Shuttle from Lower", "Lower", 0, 31,
         "g3", "users", "Sort, pack and hand out groceries. Shuttle leaves at 9:40.", []),
        ("kaggle", "Kaggle build night", "ds", None, "Academic", at(15, 18), None, "Fulton 310", "Lower", 0, 41,
         "g4", "spark", "Teams of 3–4, beginners welcome, and yes there will be a leaderboard.", []),
        ("fenway", "Guest talk: data at Fenway", "ds", None, "Academic", at(22, 18), None, "Devlin 101", "Upper", 0, 77,
         "g2", "code", "How the Red Sox use data on and off the field.", []),
    ]
    for key, title, club, host, cat, start, end, loc, area, price, base, grad, icon, desc, going in events:
        e = Event.objects.create(title=title, club=C[club] if club else None, host=S[host] if host else None,
                                 category=cat, starts_at=start, ends_at=end, location=loc, area=area, price=price,
                                 base_going=base, gradient=grad, icon=icon, description=desc)
        e.attendees.set([S[g] for g in going])
        E[key] = e
    EventComment.objects.create(event=E["acoustic"], author=S["PriyaS"], body="Do I need my BC ID?")
    EventComment.objects.create(event=E["acoustic"], club=C["music"], body="Yes, bring your BC ID.")

    # Posts
    posts = [
        (dict(author=me, club=C["run"], gradient="g3", icon="run", base_likes=54, comment_count=12, event=E["run"],
              content="Saturday 9am Reservoir meetup. All paces welcome, first-timers get a free singlet."), ago(hours=1)),
        (dict(author=S["LenaP"], club=C["photo"], gradient="g4", icon="camera", base_likes=33, comment_count=8, event=E["shoot"],
              content="Fall shoot signups are open, only 12 spots left. Thursday 5pm on the O’Neill steps."), ago(hours=3)),
        (dict(author=S["MateoJ"], base_likes=8, comment_count=3,
              content="Anyone up for the Reservoir run at 9? Meeting at the Mods gate."), ago(minutes=20)),
        (dict(author=S["PriyaN"], club=C["ds"], gradient="g2", icon="code", base_likes=48, comment_count=15, pinned=True, event=E["pandas"],
              content="Intro to Pandas is next Wednesday, 6pm in Fulton 310. Snacks are on us. Bring a laptop and a dataset you’re curious about."), ago(hours=2)),
        (dict(author=S["PriyaN"], club=C["ds"], gradient="g4", icon="spark", base_likes=33, comment_count=8,
              content="Kaggle build night is back. Teams of 3–4, beginners welcome, and yes there will be a leaderboard."), ago(days=1)),
        (dict(author=S["AmaraK"], base_likes=5, comment_count=2,
              content="Looking for a study partner for the CSCI 1101 midterm. Bapst, Thursday night?"), ago(hours=5)),
        (dict(author=S["PriyaS"], club=C["music"], gradient="g1", icon="music", base_likes=21, comment_count=4, event=E["acoustic"],
              content="Acoustic Night lineup is set: six acts, one open slot. DM us if you want it."), ago(hours=6)),
    ]
    for fields, created in posts:
        p = Post.objects.create(**fields)
        Post.objects.filter(pk=p.pk).update(created_at=created)
    Post.objects.get(content__startswith="Saturday 9am").interests.set([I["Running"]])
    Post.objects.get(content__startswith="Fall shoot").interests.set([I["Photography"]])
    Post.objects.get(content__startswith="Intro to Pandas").interests.set([I["CS"]])
    Post.objects.get(content__startswith="Acoustic Night lineup").interests.set([I["Live music"]])

    # Listings
    L = {}
    listings = [
        ("fridge", "SarahK", "Mini-fridge", 40, "Furniture", "Lower", "", "g2", "fridge", 3, False, ago(hours=1),
         "Works great, cold in 20 minutes. Selling because I’m graduating. Must go by Friday."),
        ("textbook", "JordanD", "Data Science textbook", 35, "Textbooks", "Lower", "Walsh", "g5", "book", 1, False, ago(minutes=2),
         "Intro to Data Science, 3rd edition. A few highlights, otherwise like new."),
        ("bike", "SarahK", "Commuter bike", 90, "Bikes", "Newton", "", "g3", "bike", 0, False, ago(hours=4),
         "Hybrid bike with lights and a lock. Perfect for the Newton shuttle days."),
        ("tickets", "MikeT", "Game tickets ×2", 25, "Tickets", "Lower", "", "g4", "ticket", 2, False, ago(hours=7),
         "Two student-section tickets for Saturday. Can’t make it anymore."),
        ("boxes", "MikeT", "Moving boxes", 0, "Other", "Mods", "", "g6", "bag", 0, False, ago(days=1),
         "About 10 flattened boxes. Free, just come grab them."),
        ("guitar", "PriyaS", "Acoustic guitar", 60, "Other", "Upper", "", "g1", "music", 0, False, ago(days=1),
         "Yamaha acoustic with a soft case and spare strings."),
        ("notes", "DanaL", "Econ 1131 notes", 20, "Textbooks", "Upper", "O’Neill", "g5", "book", 0, False, ago(days=2),
         "Typed notes for the whole semester, organized by lecture."),
        ("lamp", "JordanD", "Desk lamp", 15, "Furniture", "Lower", "Walsh", "g2", "bag", 0, False, ago(days=2),
         "LED desk lamp with three brightness levels."),
        ("cliplamp", "SarahK", "Clip-on reading lamp", 10, "Furniture", "Lower", "", "g5", "bag", 0, True, ago(days=6),
         "Sold, thanks!"),
    ]
    for key, seller, title, price, cat, area, loc, grad, icon, inq, sold, created, desc in listings:
        l = Listing.objects.create(seller=S[seller], title=title, price=price, category=cat, area=area, location=loc,
                                   gradient=grad, icon=icon, inquiries=inq, sold=sold, description=desc)
        Listing.objects.filter(pk=l.pk).update(created_at=created)
        L[key] = l
    L["fridge"].saved_by.add(me)
    L["tickets"].saved_by.add(me)

    # Message threads
    def thread(kind, members, msgs, minutes_ago, unread=0, **kw):
        t = Thread.objects.create(kind=kind, unread=unread, updated_at=ago(minutes=minutes_ago), **kw)
        t.participants.set([S[m] for m in members])
        for i, (who, body) in enumerate(msgs):
            Message.objects.create(thread=t, sender=S[who], body=body,
                                   created_at=ago(minutes=minutes_ago + (len(msgs) - i) * 3))
        return t

    sarah = thread("market", ["JordanD", "SarahK"], [
        ("JordanD", "Hi! Is the mini-fridge still available?"),
        ("SarahK", "Yes! Can meet at O’Neill?"),
        ("JordanD", "Perfect, 5pm works."),
        ("SarahK", "See you at 5. Should I bring a dolly?"),
        ("JordanD", "Yes please! I’ll meet you at the front desk."),
    ], 10, unread=1, listing=L["fridge"])
    thread("dm", ["JordanD", "MateoJ"], [("MateoJ", "Running tomorrow before class?")], 40)
    thread("club", ["JordanD", "MateoJ", "TheoB", "OmarS"], [
        ("MateoJ", "Sat 9am at the Reservoir, who’s in?"), ("TheoB", "In. Bringing a friend."),
        ("OmarS", "Same. Mods gate?")], 90, unread=3, club=C["run"])
    thread("market", ["JordanD", "MikeT"], [("JordanD", "Are the tickets still available?"),
                                            ("MikeT", "Yep. See you at Walsh?")], 180, listing=L["tickets"])
    thread("club", ["JordanD", "SarahK", "LenaP"], [("LenaP", "Shoot signups are open!")], 300, club=C["photo"])
    thread("club", ["JordanD", "AmaraK", "PriyaN", "LeoK", "AnaG", "KaiR"], [
        ("LeoK", "Room is booked for Pandas night."), ("AmaraK", "Can’t wait")], 600, club=C["ds"])

    # Notifications
    for text, meta, av, icon, color, url, unread in [
        ("Dana L. sent you a connection request", "Connections · 5m ago", "", "users", "c2", "/connections/", True),
        ("Sarah: “See you at 5”", "Market message · 10m ago", "SK", "", "c5", f"/messages/{sarah.pk}/", True),
        ("Amara K. is going to Study break: pancakes", "RSVP · 30m ago", "", "ticket", "c3", f"/events/{E['pancakes'].pk}/", True),
        ("Acoustic Night starts at 7pm", "Event reminder · 2h ago", "", "ticket", "c4", f"/events/{E['acoustic'].pk}/", True),
        ("Running Club posted 3 updates", "Club · Yesterday", "RC", "", "c3", f"/clubs/{C['run'].pk}/", False),
    ]:
        Notification.objects.create(student=me, text=text, meta=meta, avatar_text=av, icon=icon, color=color,
                                    url=url, unread=unread)
    NotificationSettings.objects.create(student=me)


def unload(apps, schema_editor):
    for name in ["Notification", "NotificationSettings", "Message", "Thread", "Listing", "Post", "EventComment",
                 "Event", "Membership", "Club", "Connection", "Student", "Interest"]:
        apps.get_model("turma", name).objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("turma", "0001_initial")]
    operations = [migrations.RunPython(load, unload)]
