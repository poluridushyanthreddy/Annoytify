import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class TelegramRejectedError(Exception):
    """Telegram rejected the request."""


class TelegramDeliveryUncertain(Exception):
    """The client could not confirm whether Telegram received the message."""


def send_telegram_message(
    token: str, chat_id: int, text: str, *, timeout: float = 10
) -> int:
    """Send one plain-text message and return Telegram's message ID."""
    request = Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except HTTPError as exc:
        status = exc.code
        exc.close()
        if 400 <= status < 500 and status != 408:
            raise TelegramRejectedError(f"Telegram rejected the request (HTTP {status})") from None
        raise TelegramDeliveryUncertain(f"Telegram returned HTTP {status}") from None
    except (OSError, ValueError) as exc:
        if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
            raise TelegramDeliveryUncertain("Telegram request timed out") from None
        raise TelegramDeliveryUncertain("Could not confirm Telegram delivery") from None

    if isinstance(payload, dict):
        if payload.get("ok") is False:
            raise TelegramRejectedError("Telegram rejected the request")
        result = payload.get("result")
        if payload.get("ok") is True and isinstance(result, dict):
            message_id = result.get("message_id")
            if type(message_id) is int:
                return message_id

    raise TelegramDeliveryUncertain("Telegram response did not confirm delivery")
