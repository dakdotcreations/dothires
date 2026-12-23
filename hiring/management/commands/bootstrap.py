from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from hiring.identity import normalize
from hiring.models import User


class Command(BaseCommand):
    help = "Create a new administrator with code-based enrollment"

    def add_arguments(self, parser):
        parser.add_argument("contact")

    @transaction.atomic
    def handle(self, contact, **kwargs):
        value = normalize(contact)
        fields = {"email": value}
        if User.objects.filter(**fields).exists():
            raise CommandError("Contact already registered.")
        User.objects.create_user(**fields, is_superuser=True, is_staff=True)
