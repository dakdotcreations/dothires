import csv

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from hiring.models import Exam, Question


class Command(BaseCommand):
    help = "Import an exam CSV: prompt,choices (pipe-separated),answer"

    def add_arguments(self, parser):
        parser.add_argument("exam", type=int)
        parser.add_argument("file")

    @transaction.atomic
    def handle(self, exam, file, **kwargs):
        test = Exam.objects.get(pk=exam)
        with open(file, encoding="utf-8-sig") as source:
            for row in csv.DictReader(source):
                choices = row["choices"].split("|") if row["choices"] else []
                if choices and row["answer"] not in choices:
                    raise CommandError("Missing answer in options")
                Question.objects.update_or_create(
                    exam=test,
                    prompt=row["prompt"],
                    defaults={"choices": choices, "answer": row["answer"]},
                )
