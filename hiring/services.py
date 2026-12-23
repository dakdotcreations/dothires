import random
import re
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import (
    TIERS,
    Application,
    Attempt,
    Audit,
    Badge,
    Demo,
    Invoice,
    Notification,
    Review,
    Teacher,
)


def require(condition):
    if not condition:
        raise PermissionDenied


def check(condition, message):
    if not condition:
        raise ValidationError(message)


def role(user, name):
    return user.is_authenticated and user.membership_set.filter(role=name).exists()


def verified_school(user):
    return (
        role(user, "School")
        and getattr(getattr(user, "school", None), "status", None) == "Verified"
    )


def log(user, event, obj):
    Audit.objects.create(actor=user, event=event, target=f"{obj._meta.label} #{obj.pk}")


def notify(user, body):
    Notification.objects.create(user=user, body=body)
    if user.email and "Email" in user.channels:
        Notification.objects.create(
            user=user, body=body, channel="Email", destination=user.email
        )


def award(t, kind, issuer="System", valid=True, expires=None):
    if not valid:
        t.badge_set.filter(kind=kind).delete()
        return
    _, created = Badge.objects.update_or_create(
        teacher=t, kind=kind, defaults={"issuer": str(issuer), "expires": expires}
    )
    if created:
        notify(t.user, f"You earned the {kind} badge. Current tier: {t.tier}.")


def credentials(t, actor):
    docs = {d.kind: d.reviewed_at for d in t.document_set.filter(status="Approved")}
    for kind, types in [
        ("Identity", ["ID"]),
        ("Credentials", ["Certificate", "Qualification"]),
    ]:
        ok = all(docs.get(k) for k in types)
        award(
            t,
            kind,
            actor.pk,
            ok,
            min(docs[k] for k in types) + timedelta(days=365) if ok else None,
        )


def eligible(t, v):
    check(
        t.experience >= v.experience
        and TIERS.index(t.tier) >= TIERS.index(v.minimum_tier),
        "Experience or tier below the vacancy minimum.",
    )
    check(not v.boarding or t.boarding, "This position requires boarding availability.")
    require(t.user.is_active and role(t.user, "Teacher") and t.user != v.school.user)


def clean_note(value):
    check(
        len(value) <= 200 and not re.search(r"@|(?:\d[\s().+-]*){7}", value),
        "Keep contact details private until accepted. Maximum 200 characters.",
    )
    return value


@transaction.atomic
def connect(user, v, t, source, note=""):
    require(
        v.school.status == "Verified"
        and v.school.user.is_active
        and role(v.school.user, "School")
        and v.status == "Open"
        and v.deadline >= timezone.localdate()
    )
    if source == "Applied":
        require(user == t.user and role(user, "Teacher"))
    elif source == "Recommended":
        require(user.is_staff and user.has_perm("hiring.add_application"))
    else:
        require(
            source in ("Invited", "Saved")
            and user == v.school.user
            and role(user, "School")
        )
    eligible(t, v)
    app, created = Application.objects.select_for_update().get_or_create(
        vacancy=v, teacher=t, defaults={"source": source}
    )
    if not created:
        check(
            app.source in ("Saved", "Recommended") and source in ("Applied", "Invited"),
            "Already in your pipeline.",
        )
    app.source = source
    app.status = source if source in ("Applied", "Invited") else "Shortlisted"
    app.note = clean_note(note)
    app.save()
    log(user, source, app)
    if source != "Saved":
        notify(
            t.user if source == "Invited" else v.school.user,
            f"{v.title} · {source}. Check your workspace.",
        )
    return app


def participants(app, user):
    s, t = app.vacancy.school, app.teacher
    school = user == s.user and role(user, "School")
    require(
        s.status == "Verified"
        and role(s.user, "School")
        and role(t.user, "Teacher")
        and s.user.is_active
        and t.user.is_active
        and (
            school
            or (
                user == t.user
                and role(user, "Teacher")
                and app.source in ("Applied", "Invited")
            )
        )
    )
    return school


def active(app):
    return (
        app.status not in ("Withdrawn", "Rejected")
        and not app.report_set.filter(blocked=True, resolved=False).exists()
    )


def transition(app, user, action, data):
    school = participants(app, user)
    require(active(app) and app.status != "Hired")
    if action == "Accept":
        require(
            not app.accepted
            and (
                (school and app.source == "Applied")
                or (not school and app.source == "Invited")
            )
        )
        app.accepted = True
        app.status = "Shortlisted"
    elif action == "Withdrawn":
        require(not school)
    elif action == "Rejected":
        require(school)
    else:
        require(school and app.accepted and app.status != "Offered")
        require(action in ["Interview", "Demo requested", "Offered", "Shortlisted"])
        if action == "Interview":
            app.interview_set.create(**data)
        elif action == "Offered":
            from .models import Hire

            Hire.objects.create(application=app, **data)
    if action != "Accept":
        app.status = action
    app.save()
    log(user, action, app)
    notify(
        app.teacher.user if school else app.vacancy.school.user,
        f"{app.vacancy.title} · {action}",
    )


@transaction.atomic
def confirm(app, user):
    app = Application.objects.select_for_update().get(pk=app.pk)
    require(
        not participants(app, user)
        and active(app)
        and app.accepted
        and app.status == "Offered"
    )
    v = type(app.vacancy).objects.select_for_update().get(pk=app.vacancy_id)
    check(
        v.status in ("Open", "Paused", "Expired")
        and v.application_set.filter(status="Hired").count() < v.positions,
        "Vacancy no longer available.",
    )
    h = app.hire
    h.confirmed = timezone.now()
    h.guarantee_until = h.start + timedelta(days=settings.GUARANTEE_DAYS)
    h.save()
    Invoice.objects.create(hire=h, amount=round(h.salary * settings.FEE_PERCENT / 100))
    app.status = "Hired"
    app.save()
    if v.application_set.filter(status="Hired").count() >= v.positions:
        v.status = "Filled"
        v.save()
    log(user, "Confirmed hire", h)
    for u in (v.school.user, app.teacher.user):
        notify(u, f"Hire confirmed · {v.title}. Start {h.start}.")


@transaction.atomic
def start_exam(t, exam):
    Teacher.objects.select_for_update().get(pk=t.pk)
    require(
        exam.active
        and (
            exam.section != "Subject"
            or exam.subject.casefold() == t.primary_subject.casefold()
        )
        and (not exam.level or exam.level in t.levels.split(","))
    )
    past = t.attempt_set.filter(exam=exam).order_by("-started")
    last = past.first()
    if last and not last.submitted:
        return last
    check(
        past.count() < exam.attempts
        and (
            not last
            or (
                last.score is not None
                and last.submitted + timedelta(days=exam.wait_days) <= timezone.now()
            )
        ),
        "Wait for marking or the next permitted attempt.",
    )
    bank = list(
        exam.question_set.filter(active=True).values(
            "id", "prompt", "choices", "answer"
        )
    )
    check(len(bank) >= exam.count, "The question bank is still being prepared.")
    questions = random.sample(bank, exam.count)
    for q in questions:
        random.shuffle(q["choices"])
    return Attempt.objects.create(
        teacher=t,
        exam=exam,
        questions=questions,
        due=timezone.now() + timedelta(minutes=exam.minutes),
    )


def grade(a):
    a.submitted = a.submitted or timezone.now()
    for i, q in enumerate(a.questions):
        key = str(i)
        answer = a.answers.get(key)
        if q["choices"] or not answer:
            a.marks[key] = 100 if answer and answer == q["answer"] else 0
    if len(a.marks) == len(a.questions):
        a.score = round(sum(a.marks.values()) / len(a.questions))
        if a.score >= a.exam.pass_mark and (
            a.exam.section != "Subject"
            or (
                a.exam.subject.casefold() == a.teacher.primary_subject.casefold()
                and (not a.exam.level or a.exam.level in a.teacher.levels.split(","))
            )
        ):
            award(a.teacher, a.exam.section)
        notify(a.teacher.user, f"{a.exam} result: {a.score}%")
    a.save()


RUBRIC = [
    "Subject knowledge",
    "Structure and objectives",
    "Clarity",
    "Engagement",
    "Classroom control",
    "Teaching aids",
    "Language",
    "Checking understanding",
]


@transaction.atomic
def score_demo(review, user, scores, comment):
    demo = Demo.objects.select_for_update().get(pk=review.demo_id)
    review = Review.objects.get(pk=review.pk)
    require(
        review.reviewer == user
        and demo.teacher.user != user
        and not review.submitted
        and demo.score is None
    )
    check(
        len(scores) == len(RUBRIC) and all(1 <= n <= 5 for n in scores),
        "Score each area from 1 to 5.",
    )
    review.scores = scores
    review.comment = comment
    review.submitted = timezone.now()
    review.save()
    totals = [
        sum(r.scores) / len(RUBRIC) for r in demo.review_set.exclude(submitted=None)
    ]
    log(user, "Scored demo", review)
    if len(totals) < 2:
        return
    demo.needs_third = len(totals) == 2 and abs(totals[0] - totals[1]) > 1
    if not demo.needs_third:
        demo.score = round(sum(totals) / len(totals), 2)
        if demo.score >= 4:
            award(demo.teacher, "Demo", "Review panel")
        notify(demo.teacher.user, f"Demo feedback ready · {demo.score}/5.")
    demo.save()
