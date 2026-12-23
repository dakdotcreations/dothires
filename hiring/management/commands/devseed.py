import os
from datetime import timedelta

from allauth.account.models import EmailAddress
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from hiring import models as m
from hiring.development import ADDRESSES, REVIEWERS, SCHOOLS, TEACHERS


class Command(BaseCommand):
    help = "Populate an empty local dothires_dev PostgreSQL database with example accounts."

    @transaction.atomic
    def handle(self, **options):
        if not (
            settings.DEBUG
            and settings.DEV_PASSWORD_LOGIN
            and connection.vendor == "postgresql"
            and connection.settings_dict["NAME"] == "dothires_dev"
        ):
            raise CommandError(
                "This command is limited to the local development PostgreSQL database."
            )
        password = os.environ.get("DEV_SEED_PASSWORD")
        if not password:
            raise CommandError("Set DEV_SEED_PASSWORD locally.")
        if m.User.objects.exists():
            if m.User.objects.filter(email__in=ADDRESSES.values()).count() == len(
                ADDRESSES
            ):
                self.stdout.write("Sample accounts already exist. No changes made.")
                return
            raise CommandError("Refusing to seed a populated database.")
        now = timezone.now()
        users = {}
        for name, email in ADDRESSES.items():
            create = (
                m.User.objects.create_superuser
                if name == "admin"
                else m.User.objects.create_user
            )
            user = users[name] = create(
                email, password, consent_at=now, channels=["Email"]
            )
            EmailAddress.objects.create(
                user=user, email=email, verified=True, primary=True
            )
            if name in REVIEWERS:
                m.Membership.objects.create(user=user, role="Reviewer")

        call_command("pilot")
        for n, (name, full_name) in enumerate(
            zip(TEACHERS, ("Amina Kato", "Daniel Okello", "Grace Namuli"), strict=True)
        ):
            school = users[SCHOOLS[n]].school
            school.address = f"{school.district} Central"
            school.contact_person = ("Joan Nambi", "David Ouma", "Rose Mukasa")[n]
            school.position = "Head teacher"
            school.learners = "300–500"
            school.curriculum = "Uganda national curriculum"
            school.category = "Secondary" if n == 1 else "Primary"
            school.save()
            vacancy = school.vacancy_set.get()
            user = users[name]
            m.Membership.objects.create(user=user, role="Teacher")
            teacher = m.Teacher.objects.create(
                user=user,
                name=full_name,
                district=school.district,
                experience=4 + n,
                primary_subject=vacancy.subjects,
                levels=vacancy.level,
                curricula=school.curriculum,
                education="Degree",
                qualifications="Bachelor of Education, 2019",
                languages="English, Luganda",
                skills="ICT, mentoring",
                bio=f"I teach {vacancy.subjects} through small-group activities and practical exercises.",
                contracts="Full-time",
                available_from=timezone.localdate(),
                salary_min=vacancy.salary_min,
                salary_max=vacancy.salary_max,
            )
            m.Application.objects.create(
                vacancy=vacancy,
                teacher=teacher,
                source="Invited" if n == 1 else "Applied",
                status=("Applied", "Invited", "Shortlisted")[n],
                accepted=n == 2,
            )
            if n == 0:
                lesson = m.Demo.objects.create(
                    teacher=teacher,
                    topic="Writing a descriptive paragraph",
                    live_slot=now + timedelta(days=2),
                )
                for reviewer in REVIEWERS:
                    m.Review.objects.create(demo=lesson, reviewer=users[reviewer])
        self.stdout.write(
            self.style.SUCCESS(
                f"Created {len(users)} development users and sample hiring activity."
            )
        )
