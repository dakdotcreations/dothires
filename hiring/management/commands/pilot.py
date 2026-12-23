from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from hiring import models as m


class Command(BaseCommand):
    help = "Create fictional schools, vacancies and sample exams for local testing only"

    @transaction.atomic
    def handle(self, **kwargs):
        if not settings.DEBUG:
            raise CommandError("Development only")
        today = timezone.localdate()
        for idx, (name, district, subject, level) in enumerate(
            [
                ("Acacia Grove School", "Wakiso", "English", "Upper primary"),
                ("Lakeside Heights College", "Jinja", "Mathematics", "Lower secondary"),
                ("Sunbird Junior School", "Kampala", "Science", "Lower primary"),
            ],
            1,
        ):
            email = f"school{idx}@example.test"
            user, created = m.User.objects.get_or_create(email=email)
            if created:
                user.set_unusable_password()
                user.save()
            m.Membership.objects.get_or_create(user=user, role="School")
            school, _ = m.School.objects.get_or_create(
                user=user,
                defaults=dict(
                    name=name,
                    district=district,
                    email=email,
                    licence=f"LOCAL-{idx}",
                    status="Verified",
                    verified_at=timezone.now(),
                ),
            )
            m.Vacancy.objects.update_or_create(
                school=school,
                title=subject + " teacher",
                defaults=dict(
                    subjects=subject,
                    level=level,
                    district=district,
                    qualifications="Teaching diploma or degree",
                    salary_min=600000 + idx * 100000,
                    salary_max=1100000 + idx * 100000,
                    deadline=today + timedelta(days=14 + idx),
                    start=today + timedelta(days=40),
                    status="Open",
                    description="Plan lessons, support mixed-ability classes and share learner progress with families. Fictional pilot vacancy.",
                ),
            )
        for subject, prompt, answer, other in [
            (
                "English",
                "Which word is a verb in “Birds sing sweetly”?",
                "sing",
                ["Birds", "sweetly"],
            ),
            ("Mathematics", "What is 15% of 200?", "30", ["15", "25", "35"]),
            (
                "Science",
                "Which part of a plant absorbs water from the soil?",
                "Roots",
                ["Flowers", "Fruit"],
            ),
            (
                "Pedagogy",
                "What gives the strongest evidence of understanding?",
                "An independent worked example",
                ["Silence", "A completed register"],
            ),
        ]:
            exam, _ = m.Exam.objects.get_or_create(
                subject=subject,
                defaults=dict(
                    section="Pedagogy" if subject == "Pedagogy" else "Subject", count=1
                ),
            )
            m.Question.objects.get_or_create(
                exam=exam,
                prompt=prompt,
                defaults=dict(answer=answer, choices=[answer, *other]),
            )
