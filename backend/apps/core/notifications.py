import json
import logging

from django.conf import settings
from pywebpush import WebPushException, webpush
from requests import Session as RequestsSession

from .models import Notification, PushSubscription


logger = logging.getLogger(__name__)


def deliver_push(notification_id):
    if not (settings.WEB_PUSH_PUBLIC_KEY and settings.WEB_PUSH_PRIVATE_KEY and settings.WEB_PUSH_SUBJECT):
        return
    notification = Notification.objects.filter(
        pk=notification_id,
        recipient__is_active=True,
        recipient__notification_preferences__push_enabled=True,
    ).first()
    if notification is None:
        return
    subscriptions = PushSubscription.objects.filter(user=notification.recipient)
    for subscription in subscriptions:
        try:
            with RequestsSession() as session:
                session.max_redirects = 0
                webpush(
                    subscription_info={
                        "endpoint": subscription.endpoint,
                        "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                    },
                    data=json.dumps({"body": "You have a new notification.", "tag": f"notification-{notification.pk}"}),
                    vapid_private_key=settings.WEB_PUSH_PRIVATE_KEY,
                    vapid_claims={"sub": settings.WEB_PUSH_SUBJECT},
                    timeout=5,
                    ttl=3600,
                    requests_session=session,
                )
        except WebPushException as error:
            if error.response is not None and error.response.status_code in (404, 410):
                subscription.delete()
            else:
                logger.warning("Browser push delivery failed for notification %s", notification.pk)
        except Exception:
            logger.warning("Browser push delivery failed for notification %s", notification.pk)