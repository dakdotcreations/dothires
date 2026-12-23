import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models as m
from django.utils import timezone

from accounts.models import User


def options(*items):
    return [(x, x) for x in items]


def choice(*items):
    return m.CharField(max_length=48, choices=options(*items), default=items[0])


def fk(model, **kw):
    return m.ForeignKey(model, on_delete=m.CASCADE, **kw)


def text(**kw):
    return m.CharField(max_length=200, **kw)


def percent(default):
    return m.PositiveSmallIntegerField(
        default=default, validators=[MaxValueValidator(100)]
    )


def one(model):
    return m.OneToOneField(model, on_delete=m.CASCADE)


def private_path(instance, name):
    return "uploads/" + uuid.uuid4().hex + "." + name.split(".")[-1].lower()


LEVELS = [
    "Nursery",
    "Lower primary",
    "Upper primary",
    "Lower secondary",
    "Upper secondary",
    "Other",
]
CONTRACTS = ["Full-time", "Part-time", "Relief"]
TIERS = ["Registered", "Verified", "Assessed", "Top Rated"]


class Membership(m.Model):
    user = fk(User)
    role = choice("Teacher", "School", "Reviewer")

    class Meta:
        unique_together = ("user", "role")


class Challenge(m.Model):
    id = m.UUIDField(primary_key=True, default=uuid.uuid4)
    contact = text()
    role = text(blank=True)
    digest = text()
    sent = m.DateTimeField(auto_now_add=True)
    tries = m.PositiveSmallIntegerField(default=0)
    remember = m.BooleanField(default=False)


class Teacher(m.Model):
    user = one(User)
    name = text()
    photo = m.ImageField(upload_to=private_path, blank=True)
    birth_date = m.DateField(null=True, blank=True)
    gender = text(blank=True)
    district = text(db_index=True)
    relocate = m.BooleanField(default=False)
    preferred_districts = text(blank=True)
    boarding = m.BooleanField(default=False)
    primary_subject = text(db_index=True)
    other_subjects = text(blank=True)
    levels = text()
    curricula = text()
    experience = m.PositiveSmallIntegerField(
        verbose_name="Years teaching", validators=[MaxValueValidator(80)]
    )
    previous_schools = m.TextField(blank=True, help_text="School, role and dates")
    education = text(help_text="Highest qualification")
    qualifications = m.TextField(help_text="Include institutions and award years")
    registration = text(blank=True)
    languages = text()
    skills = text(blank=True, help_text="Separate skills with commas")
    bio = m.TextField(max_length=700)
    contracts = text()
    available_from = m.DateField()
    schedule = text(blank=True)
    salary_min = m.PositiveIntegerField(default=0)
    salary_max = m.PositiveIntegerField(default=0)

    def __str__(self):
        return self.name

    @property
    def completeness(self):
        items = [
            self.name,
            self.district,
            self.primary_subject,
            self.levels,
            self.education,
            self.qualifications,
            self.bio,
            self.languages,
            self.available_from,
            self.birth_date,
            self.photo,
            self.contracts,
            self.curricula,
            self.skills,
        ]
        uploaded = {doc.kind for doc in self.document_set.all()}
        items += [k in uploaded for k in ("ID", "Certificate", "Qualification", "CV")]
        items += [self.reference_set.count() >= 2]
        return round(sum(map(bool, items)) * 100 / len(items))

    @property
    def valid_badges(self):
        now = timezone.now()
        return [b for b in self.badge_set.all() if not b.expires or b.expires > now]

    @property
    def tier(self):
        active = {b.kind for b in self.valid_badges}
        if self.completeness < 80 or not active >= {
            "Identity",
            "Credentials",
            "References",
        }:
            return TIERS[0]
        if not active >= {"Subject", "Pedagogy"}:
            return TIERS[1]
        if active >= {"Demo", "Performance"}:
            return TIERS[3]
        return TIERS[2]


class Badge(m.Model):
    teacher = fk(Teacher)
    kind = choice(
        "Identity",
        "Credentials",
        "References",
        "Subject",
        "Pedagogy",
        "Demo",
        "Performance",
        "Digital",
    )
    issued = m.DateTimeField(auto_now_add=True)
    issuer = text()
    expires = m.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("teacher", "kind")


class Document(m.Model):
    teacher = fk(Teacher)
    kind = choice("ID", "Certificate", "Qualification", "CV", "Recommendation")
    file = m.FileField(upload_to=private_path)
    digest = text(unique=True)
    status = choice("Pending", "Approved", "Rejected", "Re-upload", "Expired")
    reason = text(blank=True)
    reviewed_by = fk(User, null=True, blank=True)
    reviewed_at = m.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("teacher", "kind")

    def __str__(self):
        return f"{self.teacher} · {self.kind}"


class Reference(m.Model):
    teacher = fk(Teacher)
    name = text()
    contact = text()
    relationship = text()
    token = m.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created = m.DateTimeField(auto_now_add=True)
    received = m.DateTimeField(null=True, blank=True)
    recommend = m.BooleanField(null=True)
    comment = m.TextField(blank=True)

    class Meta:
        unique_together = ("teacher", "contact")


class School(m.Model):
    user = one(User)
    name = text()
    logo = m.ImageField(upload_to=private_path, blank=True)
    category = choice("Primary", "Secondary", "Both")
    ownership = text(default="Private")
    district = text(db_index=True)
    address = text()
    contact_person = text()
    position = text()
    phone = text(blank=True, editable=False)
    email = m.EmailField()
    learners = text()
    format = choice("Day", "Boarding", "Both")
    curriculum = text()
    website = m.URLField(blank=True)
    licence = text(unique=True)
    proof = m.FileField(upload_to=private_path)
    status = choice("Pending", "Verified", "Suspended")
    verified_at = m.DateTimeField(blank=True, null=True)

    def __str__(self):
        return self.name


class Vacancy(m.Model):
    school = fk(School)
    title = text()
    subjects = text(db_index=True)
    level = choice(*LEVELS)
    contract = choice(*CONTRACTS)
    positions = m.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1)]
    )
    district = text(db_index=True)
    boarding = m.BooleanField(default=False)
    salary_min = m.PositiveIntegerField()
    salary_max = m.PositiveIntegerField()
    qualifications = text()
    minimum_tier = choice(*TIERS)
    experience = m.PositiveSmallIntegerField(default=0)
    curriculum = text(blank=True)
    skills = text(blank=True)
    start = m.DateField()
    deadline = m.DateField(db_index=True)
    description = m.TextField()
    status = choice("Draft", "Open", "Paused", "Filled", "Closed", "Expired")
    created = m.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.title} · {self.school}"

    @classmethod
    def live(cls):
        return cls.objects.select_related("school").filter(
            school__status="Verified",
            school__user__is_active=True,
            school__user__membership__role="School",
            status="Open",
            deadline__gte=timezone.localdate(),
        )


class Application(m.Model):
    vacancy = fk(Vacancy)
    teacher = fk(Teacher)
    source = choice("Applied", "Invited", "Recommended", "Saved")
    status = choice(
        "Applied",
        "Shortlisted",
        "Invited",
        "Interview",
        "Demo requested",
        "Offered",
        "Hired",
        "Rejected",
        "Withdrawn",
    )
    accepted = m.BooleanField(default=False)
    note = text(blank=True)
    private_notes = m.TextField(blank=True)
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("vacancy", "teacher")

    def __str__(self):
        return f"{self.teacher} · {self.vacancy}"


class Message(m.Model):
    application = fk(Application)
    sender = fk(User)
    body = m.TextField(max_length=1500)
    attachment = m.FileField(upload_to=private_path, blank=True)
    created = m.DateTimeField(auto_now_add=True)
    read_at = m.DateTimeField(null=True, blank=True)


class Interview(m.Model):
    application = fk(Application)
    method = choice("In person", "Video")
    location = text()
    slot = m.DateTimeField()
    confirmed = m.BooleanField(default=False)
    reminded = m.BooleanField(default=False)


class Hire(m.Model):
    application = one(Application)
    start = m.DateField()
    salary = m.PositiveIntegerField(validators=[MinValueValidator(1)])
    confirmed = m.DateTimeField(blank=True, null=True)
    guarantee_until = m.DateField(blank=True, null=True)

    def __str__(self):
        return str(self.application)


class Invoice(m.Model):
    hire = one(Hire)
    amount = m.PositiveIntegerField()
    status = choice("Due", "Paid", "Credited", "Refunded")
    reference = text(blank=True)
    paid_at = m.DateTimeField(null=True, blank=True)
    created = m.DateTimeField(auto_now_add=True)


class Exam(m.Model):
    section = choice("Subject", "Pedagogy", "Digital")
    subject = text()
    level = text(blank=True)
    minutes = m.PositiveSmallIntegerField(default=20, validators=[MinValueValidator(1)])
    count = m.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1)])
    pass_mark = percent(70)
    attempts = m.PositiveSmallIntegerField(default=3)
    wait_days = m.PositiveSmallIntegerField(default=14)
    active = m.BooleanField(default=True)

    def __str__(self):
        return f"{self.subject} {self.level}"


class Question(m.Model):
    exam = fk(Exam)
    prompt = m.TextField()
    choices = m.JSONField(
        default=list,
        blank=True,
        help_text="JSON list of options. Leave empty for written answers.",
    )
    answer = text(blank=True)
    active = m.BooleanField(default=True)

    def __str__(self):
        return self.prompt[:60]


class Attempt(m.Model):
    teacher = fk(Teacher)
    exam = fk(Exam)
    started = m.DateTimeField(auto_now_add=True)
    due = m.DateTimeField()
    questions = m.JSONField()
    answers = m.JSONField(default=dict, blank=True)
    flags = m.JSONField(default=list, blank=True)
    submitted = m.DateTimeField(null=True, blank=True)
    reviewer = fk(User, null=True, blank=True)
    marks = m.JSONField(default=dict, blank=True)
    score = m.PositiveSmallIntegerField(null=True, blank=True)


class Demo(m.Model):
    teacher = fk(Teacher)
    topic = text()
    video = m.FileField(upload_to=private_path, blank=True)
    live_slot = m.DateTimeField(null=True, blank=True)
    submitted = m.DateTimeField(auto_now_add=True)
    score = m.FloatField(null=True, blank=True)
    needs_third = m.BooleanField(default=False)

    def __str__(self):
        return self.topic


class Review(m.Model):
    demo = fk(Demo)
    reviewer = fk(User)
    scores = m.JSONField(null=True, blank=True)
    comment = m.TextField(blank=True)
    submitted = m.DateTimeField(null=True, blank=True)
    pay_due = m.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("demo", "reviewer")


class Notification(m.Model):
    user = fk(User, null=True)
    channel = choice("Inbox", "Email")
    destination = text(blank=True)
    body = m.TextField()
    created = m.DateTimeField(auto_now_add=True)
    sent = m.DateTimeField(null=True)
    tries = m.PositiveSmallIntegerField(default=0)


class Report(m.Model):
    actor = fk(User)
    application = fk(Application)
    reason = m.TextField()
    blocked = m.BooleanField(default=True)
    resolved = m.BooleanField(default=False)


class Audit(m.Model):
    actor = fk(User, null=True)
    event = text()
    target = text()
    created = m.DateTimeField(auto_now_add=True)
