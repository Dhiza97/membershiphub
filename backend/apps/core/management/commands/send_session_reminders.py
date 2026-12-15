from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.core.models import Enrollment, Notification, Session
from apps.core.notifications import deliver_push


class Command(BaseCommand):
    help = "Create reminders for sessions starting within the next 24 hours."

    def handle(self, *args, **options):
        now = timezone.now()
        deadline = now + timedelta(hours=24)
        sessions = Session.objects.filter(
            status=Session.Status.SCHEDULED,
            date__gte=now.date() - timedelta(days=1),
            date__lte=deadline.date() + timedelta(days=1),
        ).select_related("cohort__branch")
        created_count = 0
        for session in sessions:
            branch_timezone = ZoneInfo(session.cohort.schedule_timezone)
            starts_at = datetime.combine(session.date, session.start_time, tzinfo=branch_timezone)
            if not now < starts_at <= deadline:
                continue
            enrollments = Enrollment.objects.filter(
                cohort=session.cohort,
                student__is_active=True,
            ).exclude(student__notification_preferences__reminders_enabled=False).select_related("student")
            for enrollment in enrollments:
                notification, created = Notification.objects.get_or_create(
                    recipient=enrollment.student,
                    session=session,
                    kind=Notification.Kind.REMINDER,
                    defaults={
                        "cohort": session.cohort,
                        "title": "Upcoming session",
                        "message": f"{session.title} starts {session.date:%b %d} at {session.start_time:%H:%M} ({session.cohort.schedule_timezone}).",
                    },
                )
                if created:
                    transaction.on_commit(lambda notification_id=notification.pk: deliver_push(notification_id))
                created_count += int(created)
        self.stdout.write(f"Created {created_count} session reminder(s).")