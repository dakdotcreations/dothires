from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404 as get
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import forms as f
from . import models as m
from . import services as s


def jobs(request):
    query = request.GET.get("q", "").strip()
    district = request.GET.get("district", "").strip()
    districts = (
        m.Vacancy.live()
        .order_by("district")
        .values_list("district", flat=True)
        .distinct()
    )
    sort = request.GET.get("sort")
    order = {"salary": "-salary_max", "closing": "deadline"}.get(sort, "-created")
    rows = (
        m.Vacancy.live()
        .filter(
            Q(subjects__icontains=query)
            | Q(title__icontains=query)
            | Q(school__name__icontains=query),
            district__icontains=district,
        )
        .order_by(order, "-pk")
    )
    page = Paginator(rows, 12).get_page(request.GET.get("page"))
    return render(request, "jobs.html", locals())


def job(request, pk):
    v = get(m.Vacancy.live(), pk=pk)
    apply = s.role(request.user, "Teacher")
    if apply:
        existing = v.application_set.filter(
            teacher__user=request.user, source__in=["Applied", "Invited"]
        ).first()
    return render(request, "job.html", locals())


@login_required
def desk(request):
    user = request.user
    roles = list(user.membership_set.values_list("role", flat=True))
    t = getattr(user, "teacher", None)
    school = getattr(user, "school", None)
    inbox = user.notification_set.filter(channel="Inbox").order_by("-created")[:10]
    if "Teacher" in roles and t:
        exams = m.Exam.objects.filter(
            Q(section="Pedagogy")
            | Q(section="Digital")
            | Q(subject__iexact=t.primary_subject),
            active=True,
            level__in=[""] + t.levels.split(","),
        )
        applications = t.application_set.filter(
            source__in=["Applied", "Invited"]
        ).select_related("vacancy__school")
    if "Reviewer" in roles:
        reviews = user.review_set.filter(submitted=None).exclude(
            demo__teacher__user=user
        )
        marking = user.attempt_set.filter(score=None, submitted__isnull=False).exclude(
            teacher__user=user
        )
    return render(request, "desk.html", locals())


@login_required
@require_POST
def settings_view(request):
    user = request.user
    if request.POST.get("action") in ("Delete", "Deactivate"):
        user.deletion_requested = request.POST["action"] == "Delete"
        user.is_active = False
        user.save()
        s.log(user, request.POST["action"], user)
        logout(request)
        return redirect("/")
    user.channels = [k for k in request.POST.getlist("channels") if k == "Email"]
    user.save()
    messages.success(request, "Email preferences saved.")
    return redirect("desk")


def editor(request, title, form, hint=""):
    return render(request, "editor.html", locals())


@login_required
@transaction.atomic
def edit(request, kind, pk=None):
    user = request.user
    school = kind in ("school", "vacancy")
    s.require(s.role(user, "School" if school else "Teacher"))
    instance = None
    hint = "Fields marked optional can be completed later."
    if kind == "school":
        instance = m.School.objects.select_for_update().filter(user=user).first()
        s.require(not instance or instance.status != "Suspended")
        hint = "Upload your registration as PDF or DOCX. Changes require another verification review."
    elif kind == "profile":
        instance = getattr(user, "teacher", None)
    elif kind == "vacancy":
        org = get(m.School, user=user, status="Verified")
        if pk:
            instance = get(
                m.Vacancy,
                school=org,
                pk=pk,
                status__in=["Draft", "Open", "Paused", "Closed"],
            )
    else:
        t = get(m.Teacher, user=user)
        hint = {
            "document": "PDF or DOCX · 8 MB maximum. Submitting the same category replaces its previous file.",
            "reference": "Ask your referee first. We will send a private form link.",
            "demo": "Teach a 5–10 minute lesson. MP4 or WebM up to 100 MB. Upload on Wi-Fi to save data, or suggest a live time (EAT).",
        }[kind]
        if kind == "document":
            instance = t.document_set.filter(kind=request.POST.get("kind")).first()
    cls = {
        "school": f.School,
        "profile": f.Profile,
        "vacancy": f.Job,
        "reference": f.Referee,
        "document": f.Document,
        "demo": f.Demo,
    }[kind]
    form = cls(request.POST or None, request.FILES or None, instance=instance)
    if form.is_valid():
        obj = form.save(commit=False)
        if kind in ("profile", "school"):
            obj.user = user
            if school:
                obj.status = "Pending"
                obj.verified_at = None
            elif instance and {
                "name",
                "birth_date",
                "qualifications",
                "registration",
                "education",
            } & set(form.changed_data):
                obj.document_set.update(status="Pending", reviewed_at=None)
                s.credentials(obj, user)
            if (
                kind == "profile"
                and instance
                and {"primary_subject", "levels"} & set(form.changed_data)
            ):
                obj.badge_set.filter(kind="Subject").delete()
        elif kind == "vacancy":
            obj.school = org
        else:
            obj.teacher = t
            if kind == "reference":
                if (
                    obj.contact == user.email
                    or t.reference_set.filter(contact=obj.contact).exists()
                ):
                    form.add_error("contact", "Use a different referee.")
                    return editor(request, kind, form, hint)
                url = settings.PUBLIC_URL + reverse("reply", args=[obj.token])
                m.Notification.objects.create(
                    channel="Email",
                    destination=obj.contact,
                    body=f"{t.name} requested a teaching reference. Reply privately at {url}",
                )
            if kind == "document":
                s.require("file" in request.FILES)
                obj.status = "Pending"
                obj.reason = ""
                obj.reviewed_at = obj.reviewed_by = None
        obj.save()
        if kind == "document":
            s.credentials(t, user)
        if (
            kind == "vacancy"
            and obj.status == "Open"
            and (not instance or "status" in form.changed_data)
        ):
            for candidate in m.Teacher.objects.filter(
                district__iexact=obj.district, user__is_active=True
            ).select_related("user"):
                if candidate.primary_subject.lower() in obj.subjects.lower():
                    s.notify(candidate.user, f"New opening · {obj} in {obj.district}")
        s.log(user, "Saved", obj)
        messages.success(request, "Saved successfully.")
        return redirect("desk")
    return editor(request, kind, form, hint)


@transaction.atomic
def reply(request, token):
    ref = get(
        m.Reference.objects.select_for_update(),
        token=token,
        received=None,
        created__gte=timezone.now() - timedelta(days=14),
    )
    form = f.Reply(request.POST or None, instance=ref)
    if form.is_valid():
        ref.received = timezone.now()
        ref.save()
        if ref.teacher.reference_set.filter(recommend=True).count() >= 2:
            s.award(ref.teacher, "References")
        messages.success(request, "Thank you. Your reference has been received.")
        return redirect("/")
    return editor(request, "Reference for " + ref.teacher.name, form)


def owned(request, pk):
    v = get(m.Vacancy, pk=pk)
    s.require(
        (
            s.role(request.user, "School")
            and v.school.user == request.user
            and v.school.status == "Verified"
        )
        or (request.user.is_staff and request.user.has_perm("hiring.add_application"))
    )
    return v


def candidates(params):
    rows = (
        m.Teacher.objects.filter(user__is_active=True, user__membership__role="Teacher")
        .select_related("user")
        .prefetch_related("badge_set", "document_set", "reference_set")
    )
    for field in ["primary_subject", "levels", "district", "contracts", "skills"]:
        if params.get(field):
            rows = rows.filter(**{field + "__icontains": params[field]})
    if params.get("relocate"):
        rows = rows.filter(relocate=True)
    if params.get("experience", "").isdigit():
        rows = rows.filter(experience__gte=int(params["experience"][:3]))
    if params.get("available"):
        try:
            rows = rows.filter(available_from__lte=params["available"])
        except ValidationError:
            raise PermissionDenied
    return sorted(
        [t for t in rows if not params.get("tier") or t.tier == params["tier"]],
        key=lambda t: (m.TIERS.index(t.tier), t.completeness),
        reverse=True,
    )


@login_required
def search(request, pk):
    v = owned(request, pk)
    admin = v.school.user != request.user
    tiers = m.TIERS
    page = Paginator(candidates(request.GET), 12).get_page(request.GET.get("page"))
    return render(request, "search.html", locals())


@login_required
@require_POST
def connect(request, pk):
    action = request.POST.get("action")
    if action == "Applied":
        v = get(m.Vacancy.live(), pk=pk)
        t = get(m.Teacher, user=request.user)
    else:
        v = owned(request, pk)
        candidate = request.POST.get("candidate", "")
        s.require(candidate.isdecimal() and len(candidate) < 19)
        t = get(m.Teacher, pk=int(candidate))
    try:
        s.connect(request.user, v, t, action, request.POST.get("note", ""))
    except ValidationError as e:
        messages.error(request, e.messages[0])
    else:
        messages.success(request, action + " successfully.")
    return redirect("desk") if action == "Applied" else redirect("search", pk)


@login_required
@transaction.atomic
def thread(request, pk):
    app = get(m.Application.objects.select_for_update(), pk=pk)
    user = request.user
    school = s.participants(app, user)
    other = app.teacher.user if school else app.vacancy.school.user
    active = s.active(app)
    action = request.POST.get("action")
    chat = f.Chat(request.POST if action == "Send" else None, request.FILES or None)
    interview = f.Interview(request.POST if action == "Interview" else None)
    offer = f.Offer(request.POST if action == "Offered" else None)
    can_accept = not app.accepted and (
        (school and app.source == "Applied") or (not school and app.source == "Invited")
    )
    if request.method == "POST":
        s.require(active)
        try:
            if action == "Report":
                s.check(
                    request.POST.get("reason", "").strip(),
                    "Describe the issue before reporting.",
                )
                m.Report.objects.create(
                    actor=user, application=app, reason=request.POST["reason"]
                )
                s.log(user, "Blocked", app)
            elif action == "Notes":
                s.require(school)
                app.private_notes = request.POST.get("notes", "")
                app.save()
            elif action == "Confirm":
                s.confirm(app, user)
            elif action == "Book":
                s.require(not school and app.accepted)
                slot_id = request.POST.get("slot", "")
                s.require(slot_id.isdecimal() and len(slot_id) < 19)
                slot = get(
                    app.interview_set,
                    pk=int(slot_id),
                    slot__gt=timezone.now(),
                    confirmed=False,
                )
                slot.confirmed = True
                slot.save()
                s.notify(other, "Interview time confirmed.")
            elif action == "Send":
                s.require(app.accepted)
                if chat.is_valid():
                    chat.instance.application = app
                    chat.instance.sender = user
                    chat.save()
                    s.notify(other, "You have a new message.")
            elif action in ("Interview", "Offered"):
                form = interview if action == "Interview" else offer
                if form.is_valid():
                    s.transition(app, user, action, form.cleaned_data)
            else:
                s.transition(app, user, action, {})
        except ValidationError as e:
            messages.error(request, e.messages[0])
        if not (chat.errors or interview.errors or offer.errors):
            return redirect("thread", pk)
    if active and app.accepted:
        app.message_set.filter(sender=other, read_at=None).update(
            read_at=timezone.now()
        )
    fee_percent = settings.FEE_PERCENT
    guarantee_days = settings.GUARANTEE_DAYS
    return render(request, "thread.html", locals())


@login_required
def download(request, kind, pk):
    user = request.user
    model, field = {
        "document": (m.Document, "file"),
        "proof": (m.School, "proof"),
        "video": (m.Demo, "video"),
        "message": (m.Message, "attachment"),
        "photo": (m.Teacher, "photo"),
        "logo": (m.School, "logo"),
    }[kind]
    obj = get(model, pk=pk)
    if kind == "message":
        s.participants(obj.application, user)
        s.require(obj.application.accepted and s.active(obj.application))
    elif kind == "video":
        s.require(
            (user.is_staff and user.has_perm("hiring.view_demo"))
            or (
                s.role(user, "Reviewer")
                and obj.review_set.filter(reviewer=user, submitted=None).exists()
                and user != obj.teacher.user
            )
        )
    elif kind == "photo":
        s.require(
            user == obj.user
            or (user.is_staff and user.has_perm("hiring.view_teacher"))
            or (
                obj.user.is_active
                and s.role(obj.user, "Teacher")
                and s.verified_school(user)
            )
        )
    elif kind == "logo":
        s.require(
            obj.status == "Verified"
            and obj.user.is_active
            and s.role(obj.user, "School")
        )
    else:
        s.require(
            user.is_staff and user.has_perm("hiring.view_" + model._meta.model_name)
        )
    file = getattr(obj, field)
    s.require(file)
    s.log(user, "Accessed " + kind, obj)
    if settings.STORAGES["default"]["BACKEND"].endswith("S3Storage"):
        return redirect(file.url)
    response = FileResponse(
        file.open(), as_attachment=kind not in ("photo", "logo", "video")
    )
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def receipt(request, pk):
    from fpdf import FPDF

    invoice = get(m.Invoice, pk=pk)
    school = invoice.hire.application.vacancy.school
    s.require(
        (request.user == school.user and s.verified_school(request.user))
        or (request.user.is_staff and request.user.has_perm("hiring.view_invoice"))
    )
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    for line in [
        "Dothires · "
        + ("Receipt" if invoice.status == "Paid" else "Invoice")
        + f" #{pk}",
        school.name,
        f"Placement · UGX {invoice.amount:,}",
        invoice.status,
        invoice.reference,
        str(invoice.paid_at or invoice.created),
    ]:
        pdf.multi_cell(
            0, 12, line.encode("latin1", "replace").decode("latin1"), new_x="LMARGIN"
        )
    return HttpResponse(bytes(pdf.output()), content_type="application/pdf")


@login_required
@require_POST
def start(request, pk):
    s.require(s.role(request.user, "Teacher") and request.POST.get("honest"))
    try:
        a = s.start_exam(get(m.Teacher, user=request.user), get(m.Exam, pk=pk))
    except ValidationError as e:
        messages.error(request, e.messages[0])
        return redirect("desk")
    return redirect("attempt", a.pk, 0)


@login_required
@transaction.atomic
def attempt(request, pk, index):
    a = get(m.Attempt.objects.select_for_update(), pk=pk, teacher__user=request.user)
    s.require(s.role(request.user, "Teacher") and index < len(a.questions))
    if a.submitted:
        return redirect("desk")
    question = a.questions[index]
    answer = a.answers.get(str(index), "")
    expired = timezone.now() >= a.due
    action = request.POST.get("action")
    if not expired and request.method == "POST":
        answer = request.POST.get("answer", "")[:3000]
        s.require(
            not answer or not question["choices"] or answer in question["choices"]
        )
        a.answers[str(index)] = answer
        if action == "hidden" and len(a.flags) < 100:
            a.flags.append(timezone.now().isoformat())
        a.save()
        if action in ["save", "hidden"]:
            return JsonResponse({"saved": True})
        if action == "next":
            return redirect("attempt", pk, min(index + 1, len(a.questions) - 1))
        if action == "back":
            return redirect("attempt", pk, max(index - 1, 0))
    if expired or action == "submit":
        s.grade(a)
        return redirect("desk")
    return render(request, "attempt.html", locals())


@login_required
@transaction.atomic
def review(request, kind, pk):
    s.require(s.role(request.user, "Reviewer"))
    if kind == "demo":
        r = get(m.Review, pk=pk, reviewer=request.user, submitted=None)
        s.require(r.demo.teacher.user != request.user)
        form = f.Rubric(request.POST or None)
        if form.is_valid():
            s.score_demo(
                r,
                request.user,
                [form.cleaned_data[k] for k in s.RUBRIC],
                form.cleaned_data["comment"],
            )
            return redirect("desk")
    else:
        a = get(
            m.Attempt.objects.select_for_update(),
            pk=pk,
            reviewer=request.user,
            submitted__isnull=False,
            score=None,
        )
        s.require(a.teacher.user != request.user)
        form = forms.Form(request.POST or None)
        for i, q in enumerate(a.questions):
            if str(i) not in a.marks:
                form.fields[str(i)] = forms.IntegerField(
                    label=q["prompt"],
                    help_text=a.answers[str(i)],
                    min_value=0,
                    max_value=100,
                )
        if form.is_valid():
            a.marks.update(form.cleaned_data)
            s.grade(a)
            s.log(request.user, "Marked", a)
            return redirect("desk")
    return render(request, "review.html", locals())


@login_required
def reports(request):
    from django.db.models import Count, Sum

    s.require(request.user.is_superuser)
    data = {
        "Accounts": m.User.objects.count(),
        "Profiles": m.Teacher.objects.count(),
        "Open jobs": m.Vacancy.live().count(),
        "Filled": m.Vacancy.objects.filter(status="Filled").count(),
        "Placements": m.Hire.objects.exclude(confirmed=None).count(),
    }
    for tier in m.TIERS:
        data[tier] = sum(t.tier == tier for t in m.Teacher.objects.all())
    for status in ["Due", "Paid", "Refunded", "Credited"]:
        data[status + " (UGX)"] = (
            m.Invoice.objects.filter(status=status).aggregate(total=Sum("amount"))[
                "total"
            ]
            or 0
        )
    tables = {
        "Teacher supply": m.Teacher.objects.values(
            "district", "primary_subject"
        ).annotate(total=Count("pk")),
        "Vacancies": m.Vacancy.live()
        .values("district", "subjects")
        .annotate(total=Count("pk")),
        "Completed reviews": m.Review.objects.exclude(submitted=None)
        .values("reviewer__email")
        .annotate(total=Count("pk"), owed=Sum("pay_due")),
        "Delivered": m.Notification.objects.exclude(sent=None)
        .values("channel")
        .annotate(total=Count("pk")),
    }
    return render(request, "reports.html", locals())
