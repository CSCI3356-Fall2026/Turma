from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

# Shared choices -----------------------------------------------------------

COLORS = [("", "Maroon"), ("c2", "Blue"), ("c3", "Green"), ("c4", "Gold"), ("c5", "Purple")]

GRADIENTS = [
    ("g1", "Maroon to gold"),
    ("g2", "Blue"),
    ("g3", "Green"),
    ("g4", "Purple"),
    ("g5", "Gold"),
    ("g6", "Grey"),
]

ICONS = [
    ("music", "Music"), ("run", "Running"), ("code", "Code"), ("camera", "Camera"),
    ("ball", "Sports"), ("book", "Book"), ("fridge", "Fridge"), ("bike", "Bike"),
    ("bag", "Bag"), ("ticket", "Ticket"), ("users", "People"), ("spark", "Spark"),
]

AREAS = [("Upper", "Upper"), ("Lower", "Lower"), ("Newton", "Newton"), ("Mods", "Mods"), ("Off-campus", "Off-campus")]

CLASS_YEARS = [("2026", "2026"), ("2027", "2027"), ("2028", "2028"), ("2029", "2029"), ("Grad", "Grad")]


class Interest(models.Model):
    name = models.CharField(max_length=50)
    icon = models.CharField(max_length=20, choices=ICONS, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


# People -------------------------------------------------------------------

class Student(models.Model):
    first_name = models.CharField(max_length=50)
    last_initial = models.CharField(max_length=2)
    email = models.EmailField(blank=True)
    class_year = models.CharField(max_length=4, choices=CLASS_YEARS, default="2029")
    major = models.CharField(max_length=80, default="Undeclared")
    second_major = models.CharField(max_length=80, blank=True)
    minor = models.CharField(max_length=80, blank=True)
    bio = models.TextField(blank=True)
    interests = models.ManyToManyField(Interest, blank=True)
    color = models.CharField(max_length=3, choices=COLORS, blank=True)
    verified = models.BooleanField(default=True)
    sales = models.PositiveIntegerField(default=0)
    rating = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    events_attended = models.PositiveIntegerField(default=0)
    # The prototype has no real login, so one student is "you".
    is_current = models.BooleanField(default=False)

    def __str__(self):
        return self.name

    @property
    def name(self):
        return f"{self.first_name} {self.last_initial}."

    @property
    def initials(self):
        return (self.first_name[:1] + self.last_initial[:1]).upper()

    @property
    def year_short(self):
        return "Grad" if self.class_year == "Grad" else "’" + self.class_year[-2:]

    def get_absolute_url(self):
        if self.is_current:
            return reverse("profile")
        return reverse("student-detail", args=[str(self.id)])

    # connections
    def connections(self):
        ids = Connection.objects.filter(accepted=True).filter(
            Q(from_student=self) | Q(to_student=self)
        ).values_list("from_student", "to_student")
        flat = {i for pair in ids for i in pair} - {self.id}
        return Student.objects.filter(id__in=flat)

    def is_connected_to(self, other):
        return Connection.objects.filter(accepted=True).filter(
            Q(from_student=self, to_student=other) | Q(from_student=other, to_student=self)
        ).exists()

    def pending_with(self, other):
        return Connection.objects.filter(accepted=False).filter(
            Q(from_student=self, to_student=other) | Q(from_student=other, to_student=self)
        ).first()


class Connection(models.Model):
    from_student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="sent_connections")
    to_student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="received_connections")
    accepted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.from_student} → {self.to_student}"


# Clubs --------------------------------------------------------------------

class Club(models.Model):
    CATEGORIES = [("Sports", "Sports"), ("Arts", "Arts"), ("Service", "Service"), ("Academic", "Academic"), ("Social", "Social")]
    PRIVACY = [("public", "Public"), ("private", "Private (invite only)")]
    KINDS = [("club", "Club"), ("group", "Group")]

    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=5, choices=KINDS, default="club")
    initials = models.CharField(max_length=3)
    category = models.CharField(max_length=20, choices=CATEGORIES, default="Social")
    privacy = models.CharField(max_length=10, choices=PRIVACY, default="public")
    description = models.TextField()
    location = models.CharField(max_length=120, blank=True)
    meets = models.CharField(max_length=120, blank=True)
    contact = models.CharField(max_length=80, blank=True)
    dues = models.CharField(max_length=40, default="Free")
    color = models.CharField(max_length=3, choices=COLORS, blank=True)
    gradient = models.CharField(max_length=2, choices=GRADIENTS, default="g2")
    icon = models.CharField(max_length=20, choices=ICONS, default="users")
    verified = models.BooleanField(default=False)
    approved = models.BooleanField(default=True)
    group_chat = models.BooleanField(default=True)
    base_members = models.PositiveIntegerField(default=0, help_text="Members not stored as rows (demo data)")
    members = models.ManyToManyField(Student, through="Membership", related_name="clubs")

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("club-detail", args=[str(self.id)])

    @property
    def member_count(self):
        return self.base_members + self.membership_set.count()

    def officers(self):
        return self.membership_set.filter(role="officer").select_related("student")


class Membership(models.Model):
    ROLES = [("member", "Member"), ("officer", "Officer")]
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    club = models.ForeignKey(Club, on_delete=models.CASCADE)
    role = models.CharField(max_length=10, choices=ROLES, default="member")
    title = models.CharField(max_length=60, blank=True)

    class Meta:
        unique_together = ["student", "club"]

    def __str__(self):
        return f"{self.student} in {self.club}"


# Events -------------------------------------------------------------------

class Event(models.Model):
    CATEGORIES = [("Social", "Social"), ("Music", "Music"), ("Sports", "Sports"), ("Academic", "Academic"), ("Service", "Service")]

    title = models.CharField(max_length=200)
    club = models.ForeignKey(Club, on_delete=models.SET_NULL, null=True, blank=True, related_name="events")
    host = models.ForeignKey(Student, on_delete=models.SET_NULL, null=True, blank=True, related_name="hosted_events")
    category = models.CharField(max_length=20, choices=CATEGORIES, default="Social")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    location = models.CharField(max_length=120)
    area = models.CharField(max_length=12, choices=AREAS, default="Lower")
    description = models.TextField()
    price = models.PositiveIntegerField(default=0, help_text="Dollars. 0 means free.")
    capacity = models.PositiveIntegerField(null=True, blank=True)
    invite_only = models.BooleanField(default=False)
    gradient = models.CharField(max_length=2, choices=GRADIENTS, default="g1")
    icon = models.CharField(max_length=20, choices=ICONS, default="ticket")
    base_going = models.PositiveIntegerField(default=0)
    attendees = models.ManyToManyField(Student, blank=True, related_name="rsvps")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("event-detail", args=[str(self.id)])

    @property
    def going_count(self):
        return self.base_going + self.attendees.count()

    @property
    def host_name(self):
        if self.club:
            return self.club.name
        return self.host.name if self.host else "BC"

    @property
    def is_tonight(self):
        now = timezone.localtime()
        return timezone.localtime(self.starts_at).date() == now.date()


class EventComment(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(Student, on_delete=models.SET_NULL, null=True, blank=True)
    club = models.ForeignKey(Club, on_delete=models.SET_NULL, null=True, blank=True)
    body = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return self.body[:40]

    @property
    def who(self):
        if self.club:
            return self.club.name
        return self.author.first_name if self.author else "Someone"


# Posts --------------------------------------------------------------------

class Post(models.Model):
    author = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="posts")
    club = models.ForeignKey(Club, on_delete=models.CASCADE, null=True, blank=True, related_name="posts",
                             help_text="Post as a club you're an officer of")
    content = models.TextField()
    link = models.URLField(blank=True)
    event = models.ForeignKey(Event, on_delete=models.SET_NULL, null=True, blank=True)
    interests = models.ManyToManyField(Interest, blank=True)
    gradient = models.CharField(max_length=2, choices=GRADIENTS, blank=True)
    icon = models.CharField(max_length=20, choices=ICONS, blank=True)
    pinned = models.BooleanField(default=False)
    base_likes = models.PositiveIntegerField(default=0)
    comment_count = models.PositiveIntegerField(default=0)
    likes = models.ManyToManyField(Student, blank=True, related_name="liked_posts")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pinned", "-created_at"]

    def __str__(self):
        return self.content[:50]

    def get_absolute_url(self):
        return reverse("home")

    @property
    def like_count(self):
        return self.base_likes + self.likes.count()


# Marketplace ---------------------------------------------------------------

class Listing(models.Model):
    CATEGORIES = [("Furniture", "Furniture"), ("Textbooks", "Textbooks"), ("Bikes", "Bikes"), ("Tickets", "Tickets"), ("Other", "Other")]
    MEETUPS = [("O’Neill Library lobby", "O’Neill Library lobby (safe spot)"), ("Lower lobby", "Lower lobby"),
               ("Walsh lobby", "Walsh lobby"), ("Newton shuttle stop", "Newton shuttle stop")]

    seller = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="listings")
    title = models.CharField(max_length=120)
    price = models.PositiveIntegerField(default=0, help_text="Dollars. 0 means free.")
    category = models.CharField(max_length=20, choices=CATEGORIES, default="Other")
    description = models.TextField()
    area = models.CharField(max_length=12, choices=AREAS, default="Lower")
    location = models.CharField(max_length=60, blank=True, help_text="e.g. Walsh")
    meetup = models.CharField(max_length=60, choices=MEETUPS, default="O’Neill Library lobby")
    gradient = models.CharField(max_length=2, choices=GRADIENTS, default="g2")
    icon = models.CharField(max_length=20, choices=ICONS, default="bag")
    sold = models.BooleanField(default=False)
    inquiries = models.PositiveIntegerField(default=0)
    saved_by = models.ManyToManyField(Student, blank=True, related_name="saved_listings")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sold", "-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("listing-detail", args=[str(self.id)])

    @property
    def price_label(self):
        return f"${self.price}" if self.price else "Free"

    @property
    def place(self):
        return self.location or self.area


# Messages -----------------------------------------------------------------

class Thread(models.Model):
    KINDS = [("dm", "Direct"), ("group", "Group"), ("market", "Market"), ("club", "Club")]
    kind = models.CharField(max_length=6, choices=KINDS, default="dm")
    name = models.CharField(max_length=80, blank=True, help_text="Group chats only")
    participants = models.ManyToManyField(Student, related_name="threads")
    club = models.ForeignKey(Club, on_delete=models.CASCADE, null=True, blank=True)
    listing = models.ForeignKey(Listing, on_delete=models.SET_NULL, null=True, blank=True)
    unread = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.name or f"Thread {self.pk}"

    def get_absolute_url(self):
        return reverse("thread-detail", args=[str(self.id)])

    def title_for(self, me):
        if self.club:
            return self.club.name
        if self.name:
            return self.name
        other = self.participants.exclude(pk=me.pk).first()
        return other.name if other else "Just you"

    def avatar_for(self, me):
        if self.club:
            return self.club.initials, self.club.color
        other = self.participants.exclude(pk=me.pk).first()
        return (other.initials, other.color) if other else ("?", "")

    def last_message(self):
        return self.messages.order_by("-created_at").first()


class Message(models.Model):
    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(Student, on_delete=models.SET_NULL, null=True, blank=True)
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return self.body[:40]


# Notifications & settings ---------------------------------------------------

class Notification(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="notifications")
    text = models.CharField(max_length=200)
    meta = models.CharField(max_length=100)
    avatar_text = models.CharField(max_length=3, blank=True)
    icon = models.CharField(max_length=20, blank=True)
    color = models.CharField(max_length=3, choices=COLORS, blank=True)
    url = models.CharField(max_length=200, default="/")
    unread = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-unread", "-created_at"]

    def __str__(self):
        return self.text


class NotificationSettings(models.Model):
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name="notification_settings")
    connection_requests = models.BooleanField(default=True)
    messages = models.BooleanField(default=True)
    rsvps = models.BooleanField("RSVPs to my events", default=True)
    events = models.BooleanField(default=True)
    clubs = models.BooleanField(default=True)
    market = models.BooleanField(default=True)
    email = models.BooleanField(default=True)

    def __str__(self):
        return f"Settings for {self.student}"
