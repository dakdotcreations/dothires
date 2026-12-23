from datetime import timedelta
from smtplib import SMTPException

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from hiring import models as m
from hiring import services as s
from hiring.identity import deliver


class Command(BaseCommand):
    help = "Expire stale records, grade timed-out tests, send reminders and drain the notification queue"

    def handle(self, **options):
        now = timezone.now()
        m.Challenge.objects.filter(sent__lt=now - timedelta(minutes=5)).delete()
        m.Vacancy.objects.filter(
            status="Open", deadline__lt=timezone.localdate()
        ).update(status="Expired")
        m.Document.objects.filter(
            status="Approved", reviewed_at__lt=now - timedelta(days=365)
        ).update(status="Expired")
        with transaction.atomic():
            for a in m.Attempt.objects.select_for_update().filter(
                submitted=None, due__lte=now
            ):
                s.grade(a)
            for i in m.Interview.objects.select_for_update().filter(
                confirmed=True,
                reminded=False,
                slot__range=(now, now + timedelta(hours=24)),
            ):
                if s.active(i.application):
                    for u in (
                        i.application.teacher.user,
                        i.application.vacancy.school.user,
                    ):
                        s.notify(
                            u,
                            f"Interview reminder · {timezone.localtime(i.slot):%d %b, %H:%M} EAT",
                        )
                i.reminded = True
                i.save()
        queue = (
            m.Notification.objects.filter(channel="Email")
            .exclude(user__is_active=False)
            .filter(sent=None, tries__lt=4)
            .order_by("pk")
        )
        for pk in list(queue.values_list("pk", flat=True)[:100]):
            with transaction.atomic():
                item = queue.select_for_update(of=("self",)).filter(pk=pk).first()
                if not item:
                    continue
                item.tries += 1
                try:
                    deliver(item.channel, item.destination, item.body)
                except OSError, SMTPException, ValueError:
                    self.stderr.write(f"Delivery failed for notification {pk}")
                else:
                    item.sent = timezone.now()
                item.save()

        for path in (settings.MEDIA_ROOT / "staging").glob("*"):
            if (
                path.is_file()
                and path.stat().st_mtime < (now - timedelta(days=2)).timestamp()
            ):
                path.unlink(missing_ok=True)
