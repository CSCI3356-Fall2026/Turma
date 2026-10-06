from django import forms

from .models import Club, Event, EventComment, Interest, Listing, NotificationSettings, Post, Student

# Widgets that let CSS do what the old JavaScript did ------------------------
# Checkboxes and radios are styled as chips / segmented buttons / switches in turma.css.

CHIPS = {"class": "chipset"}
DATETIME = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class SwitchInput(forms.CheckboxInput):
    def __init__(self, attrs=None):
        super().__init__(attrs={"class": "switch", **(attrs or {})})


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ["club", "content", "link", "event", "interests"]
        labels = {
            "club": "Post as",
            "content": "What’s happening?",
            "link": "Source or link (optional)",
            "event": "Attach an event (optional)",
            "interests": "Interest tags",
        }
        widgets = {
            "content": forms.Textarea(attrs={"placeholder": "Share an update, opportunity or plan with BC…", "rows": 4}),
            "link": forms.URLInput(attrs={"placeholder": "Paste a link to share"}),
            "interests": forms.CheckboxSelectMultiple(attrs=CHIPS),
        }

    def __init__(self, *args, me=None, **kwargs):
        super().__init__(*args, **kwargs)
        # You can only post as yourself or a club you're an officer of.
        clubs = Club.objects.filter(membership__student=me, membership__role="officer") if me else Club.objects.none()
        self.fields["club"].queryset = clubs
        self.fields["club"].empty_label = f"{me.name} (you)" if me else "You"
        self.fields["club"].help_text = ""


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ["title", "club", "category", "starts_at", "ends_at", "location", "area",
                  "description", "price", "capacity", "invite_only", "gradient", "icon"]
        labels = {
            "club": "Host (optional)",
            "starts_at": "When",
            "ends_at": "Ends (optional)",
            "location": "Where",
            "area": "Part of campus",
            "description": "Short description",
            "price": "Price in dollars (0 = free)",
            "capacity": "Capacity (optional)",
            "invite_only": "Invite-only event",
            "gradient": "Flyer color",
            "icon": "Flyer icon",
        }
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Study break: pancakes"}),
            "category": forms.RadioSelect(attrs=CHIPS),
            "starts_at": DATETIME,
            "ends_at": DATETIME,
            "location": forms.TextInput(attrs={"placeholder": "e.g. O’Neill Library lobby"}),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "What should people know? Two or three lines is plenty."}),
            "capacity": forms.NumberInput(attrs={"placeholder": "Leave blank for no limit"}),
            "invite_only": SwitchInput(),
            "gradient": forms.RadioSelect(attrs={"class": "chipset swatches"}),
        }

    def __init__(self, *args, me=None, **kwargs):
        super().__init__(*args, **kwargs)
        if me:
            self.fields["club"].queryset = Club.objects.filter(membership__student=me, membership__role="officer")
        self.fields["club"].empty_label = "Just me"
        self.fields["club"].help_text = ""
        for name in ("price", "capacity", "gradient", "icon"):
            self.fields[name].help_text = ""


class ClubForm(forms.ModelForm):
    class Meta:
        model = Club
        fields = ["kind", "name", "category", "privacy", "description", "location", "meets", "contact",
                  "gradient", "icon", "group_chat"]
        labels = {
            "kind": "Type",
            "meets": "Meets (optional)",
            "location": "Location (optional)",
            "contact": "Contact (optional)",
            "gradient": "Cover color",
            "group_chat": "Create a group chat for members",
        }
        widgets = {
            "kind": forms.RadioSelect(attrs=CHIPS),
            "name": forms.TextInput(attrs={"placeholder": "e.g. BC Climbing Club"}),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "What is this club or group about?"}),
            "meets": forms.TextInput(attrs={"placeholder": "e.g. Wed 6pm · Fulton 310"}),
            "contact": forms.TextInput(attrs={"placeholder": "@yourclub"}),
            "gradient": forms.RadioSelect(attrs={"class": "chipset swatches"}),
            "group_chat": SwitchInput(),
        }


class ListingForm(forms.ModelForm):
    class Meta:
        model = Listing
        fields = ["title", "price", "category", "description", "area", "location", "meetup", "gradient", "icon"]
        labels = {
            "price": "Price in dollars (0 = free)",
            "area": "Part of campus",
            "location": "Dorm or building (optional)",
            "meetup": "Meetup spot",
            "gradient": "Photo color",
            "icon": "Photo icon",
        }
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "What are you selling?"}),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "Condition, why you’re selling, anything a buyer should know"}),
            "gradient": forms.RadioSelect(attrs={"class": "chipset swatches"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            f.help_text = ""


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ["first_name", "last_initial", "class_year", "major", "second_major", "minor", "bio", "interests"]
        labels = {
            "second_major": "Second major (optional)",
            "minor": "Minor (optional)",
        }
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3}),
            "class_year": forms.RadioSelect(attrs=CHIPS),
            "interests": forms.CheckboxSelectMultiple(attrs=CHIPS),
        }


class YearMajorForm(forms.ModelForm):
    """Onboarding step 2."""
    class Meta:
        model = Student
        fields = ["class_year", "major", "second_major", "minor"]
        labels = {"second_major": "Second major (optional)", "minor": "Minor (optional)"}
        widgets = {"class_year": forms.RadioSelect(attrs=CHIPS)}


class InterestsForm(forms.ModelForm):
    """Onboarding step 3."""
    class Meta:
        model = Student
        fields = ["interests"]
        widgets = {"interests": forms.CheckboxSelectMultiple(attrs=CHIPS)}


ON_OFF = [(False, "Off"), (True, "Instant")]


class SettingsForm(forms.ModelForm):
    class Meta:
        model = NotificationSettings
        fields = ["connection_requests", "messages", "rsvps", "events", "clubs", "market", "email"]
        widgets = {"email": SwitchInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ["connection_requests", "messages", "rsvps", "events", "clubs", "market"]:
            self.fields[name] = forms.TypedChoiceField(
                choices=ON_OFF, coerce=lambda v: v in (True, "True"),
                widget=forms.RadioSelect(attrs={"class": "seg"}), label=self.fields[name].label,
            )


class CommentForm(forms.ModelForm):
    class Meta:
        model = EventComment
        fields = ["body"]
        labels = {"body": ""}
        widgets = {"body": forms.TextInput(attrs={"placeholder": "Ask a question or say you’re coming"})}


class MessageForm(forms.Form):
    body = forms.CharField(label="", max_length=2000,
                           widget=forms.TextInput(attrs={"placeholder": "Write a message", "autocomplete": "off"}))


class AnnouncementForm(forms.Form):
    body = forms.CharField(label="", widget=forms.TextInput(attrs={"placeholder": "Write an update…"}))


class NewChatForm(forms.Form):
    people = forms.ModelMultipleChoiceField(queryset=Student.objects.none(), label="To",
                                            widget=forms.CheckboxSelectMultiple(attrs={"class": "picklist"}))
    name = forms.CharField(label="Group name (group chats only)", required=False,
                           widget=forms.TextInput(attrs={"placeholder": "e.g. Reservoir crew"}))

    def __init__(self, *args, me=None, **kwargs):
        super().__init__(*args, **kwargs)
        if me:
            self.fields["people"].queryset = me.connections()
