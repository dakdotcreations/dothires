from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError
from ninja.security import django_auth

from . import models as m
from . import services as s
from .views import candidates

api = NinjaAPI(title="Dothires", version="1.0", auth=django_auth)


@api.exception_handler(ValidationError)
def invalid(request, exc):
    return api.create_response(request, {"detail": "; ".join(exc.messages)}, status=422)


def paged(rows, page, serialize):
    p = Paginator(rows, 20).get_page(page)
    return {
        "total": p.paginator.count,
        "page": p.number,
        "items": [serialize(row) for row in p],
    }


def vacancy(v):
    return dict(
        id=v.pk,
        title=v.title,
        school=v.school.name,
        subjects=v.subjects,
        level=v.level,
        contract=v.contract,
        district=v.district,
        salary_min=v.salary_min,
        salary_max=v.salary_max,
        deadline=v.deadline,
        description=v.description,
        minimum_tier=v.minimum_tier,
        experience=v.experience,
    )


@api.get("/vacancies", auth=None)
def vacancies(request, page: int = 1, district: str = "", subject: str = ""):
    return paged(
        m.Vacancy.live()
        .filter(district__icontains=district, subjects__icontains=subject)
        .order_by("-pk"),
        page,
        vacancy,
    )


@api.get("/vacancies/{pk}", auth=None)
def detail(request, pk: int):
    return vacancy(get_object_or_404(m.Vacancy.live(), pk=pk))


@api.get("/me")
def me(request):
    u = request.user
    return dict(
        email=u.email,
        roles=list(u.membership_set.values_list("role", flat=True)),
        channels=["Email"] if "Email" in u.channels else [],
    )


@api.get("/teachers")
def teachers(
    request,
    page: int = 1,
    primary_subject: str = "",
    district: str = "",
    tier: str = "",
    skills: str = "",
    levels: str = "",
    contracts: str = "",
    experience: int = 0,
):
    if not (
        s.role(request.user, "School")
        and m.School.objects.filter(user=request.user, status="Verified").exists()
        or (request.user.is_staff and request.user.has_perm("hiring.view_teacher"))
    ):
        raise HttpError(403, "Verified school required.")
    return paged(
        candidates(request.GET),
        page,
        lambda t: dict(
            id=t.pk,
            name=t.name,
            district=t.district,
            primary_subject=t.primary_subject,
            tier=t.tier,
            skills=t.skills,
            experience=t.experience,
            levels=t.levels,
        ),
    )


class Note(Schema):
    note: str = ""


@api.post("/vacancies/{pk}/apply")
def apply(request, pk: int, payload: Note):
    return {
        "id": s.connect(
            request.user,
            get_object_or_404(m.Vacancy.live(), pk=pk),
            get_object_or_404(m.Teacher, user=request.user),
            "Applied",
            payload.note,
        ).pk
    }


@api.post("/vacancies/{pk}/invite")
def invite(request, pk: int, teacher: int):
    return {
        "id": s.connect(
            request.user,
            get_object_or_404(m.Vacancy.live(), pk=pk, school__user=request.user),
            get_object_or_404(m.Teacher, pk=teacher),
            "Invited",
        ).pk
    }


@api.get("/conversations/{pk}/messages")
def messages(request, pk: int, page: int = 1):
    a = get_object_or_404(m.Application, pk=pk)
    s.participants(a, request.user)
    if not (a.accepted and s.active(a)):
        raise HttpError(403, "Conversation unavailable.")
    return paged(
        a.message_set.order_by("-pk"),
        page,
        lambda msg: dict(
            id=msg.pk,
            body=msg.body,
            mine=msg.sender_id == request.user.pk,
            read_at=msg.read_at,
        ),
    )


@api.get("/invoices")
def invoices(request, page: int = 1):
    if not s.verified_school(request.user):
        raise HttpError(403, "Verified school required.")
    rows = m.Invoice.objects.filter(
        hire__application__vacancy__school__user=request.user
    ).order_by("-pk")
    return paged(
        rows,
        page,
        lambda i: dict(
            id=i.pk, amount=i.amount, currency="UGX", status=i.status, paid_at=i.paid_at
        ),
    )
