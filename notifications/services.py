import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


def resend_payload(message):
    return {
        "from": os.getenv(
            "RESEND_FROM_EMAIL", "Fenix BarberShop <onboarding@resend.dev>"
        ),
        "to": [message["to"]],
        "subject": message["subject"],
        "html": message["html"],
        "text": message["text"],
    }


def send_email(message):
    subject = message.get("subject", "")
    api_key = os.getenv("RESEND_API_KEY")
    if not api_key:
        logger.warning(
            "RESEND_API_KEY is not configured; skipping email delivery: subject=%s",
            subject,
        )
        return {"sent": False, "reason": "missing_api_key"}

    request = Request(
        "https://api.resend.com/emails",
        data=json.dumps(resend_payload(message)).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    logger.info("Sending transactional email: subject=%s", subject)
    try:
        with urlopen(request, timeout=10) as response:
            response_data = json.loads(response.read().decode("utf-8"))
            logger.info(
                "Transactional email sent: subject=%s provider_message_id=%s",
                subject,
                response_data.get("id"),
            )
            return response_data
    except HTTPError as exc:
        logger.exception(
            "Resend rejected email: subject=%s status=%s",
            subject,
            exc.code,
        )
        return {"sent": False, "reason": "provider_error", "status": exc.code}
    except URLError:
        logger.exception("Resend email request failed: subject=%s", subject)
        return {"sent": False, "reason": "network_error"}
