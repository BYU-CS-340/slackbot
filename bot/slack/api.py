# Copyright 2025 Brigham Young University. All rights reserved.

import http.client
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, TypeVar

from bot import deadline
from bot.config import ConfigError, load_slackbot_auth

# Slack gives slash commands 3 seconds to respond, so keep every call short.
TIMEOUT_SECONDS = 2
RETRY_DELAY_SECONDS = 0.1
RESPONSE_URL_PREFIX = "https://hooks.slack.com/"

T = TypeVar("T")

REQUIRED_SCOPES = ("commands", "chat:write", "im:write", "files:write")

BAD_TOKEN_CODES = {"invalid_auth", "not_authed", "token_revoked", "token_expired", "account_inactive"}
RATE_LIMIT_CODES = {"ratelimited", "rate_limited"}
CANNOT_DM_CODES = {"channel_not_found", "user_not_found", "user_disabled", "cannot_dm_bot",
                   "messages_tab_disabled", "user_not_visible", "not_in_channel", "is_archived"}
# Slack failed part-way, so the request may still have taken effect.
SERVER_ERROR_CODES = {"internal_error", "fatal_error", "service_unavailable", "request_timeout"}


class SlackApiError(Exception):
    """A failed Slack call. The message is meant for the log; use advice for people."""

    def __init__(self, message: str, *, code: str = "", needed: str = "", network: bool = False,
                 can_retry: bool = False, retry_after: float | None = None,
                 outcome_unknown: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.needed = needed
        self.network = network
        self.can_retry = can_retry
        self.retry_after = retry_after
        # True if Slack may have done what was asked, so asking again could do it twice.
        self.outcome_unknown = outcome_unknown

    @property
    def advice(self) -> str:
        if self.code == "missing_scope":
            scope = f"the {self.needed} permission" if self.needed else "a permission"
            return f"The Slack app is missing {scope}. Add it under OAuth & Permissions, then reinstall the app."
        if self.code in BAD_TOKEN_CODES:
            return "Slack rejected the bot token. Copy the current one from the Slack app into the secrets file."
        if self.code in RATE_LIMIT_CODES:
            wait = f"{self.retry_after:g} seconds" if self.retry_after else "a minute"
            return f"Slack is limiting how fast the bot can send. Try again in {wait}."
        if self.code in CANNOT_DM_CODES:
            return "Slack doesn't allow the bot to message this user."
        if self.network:
            return "The server couldn't reach Slack in time."
        if self.outcome_unknown:
            return "Slack had a temporary problem."
        return "Slack rejected the request."


def time_left(deadline_at: float) -> float:
    remaining = deadline_at - time.monotonic()
    if remaining <= 0:
        raise SlackApiError("Slack took too long to respond", network=True)
    return remaining


def call(method: str, timeout: float = TIMEOUT_SECONDS, **params: Any) -> dict[str, Any]:
    """Call a Slack Web API method with form-encoded params; raise SlackApiError unless ok.

    Retries once, within the timeout, but only when Slack certainly didn't act on the request.
    """
    return _call(method, timeout, params)[0]


def granted_scopes(timeout: float = TIMEOUT_SECONDS) -> set[str]:
    """Return the bot token's scopes. Raises SlackApiError if the token doesn't work."""
    return _split_scopes(_header(_call("auth.test", timeout, {})[1], "X-OAuth-Scopes"))


def _call(method: str, timeout: float, params: dict[str, Any]) -> tuple[dict[str, Any], Any]:
    request = urllib.request.Request(
        f"https://slack.com/api/{method}",
        data=urllib.parse.urlencode(params).encode(),
        headers={"Authorization": f"Bearer {_load_token()}"},
        method="POST",
    )
    return _retry_once(lambda seconds: _send(method, request, seconds), timeout)


def post_to_channel(response_url: str, text: str, timeout: float = TIMEOUT_SECONDS) -> None:
    """Post publicly in the channel where a slash command was used, through its response_url.

    This needs no scope, and the bot doesn't have to be in the channel.
    """
    if not response_url.startswith(RESPONSE_URL_PREFIX):
        raise SlackApiError("channel message: the response_url is missing or invalid")
    request = urllib.request.Request(
        response_url,
        data=json.dumps({"response_type": "in_channel", "text": text}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    _retry_once(lambda seconds: _open("channel message", request, seconds), timeout)


def _retry_once(send: Callable[[float], T], timeout: float) -> T:
    """Call send(seconds left), and once more if Slack certainly didn't act on the first request."""
    give_up_at = time.monotonic() + timeout
    try:
        return send(time_left(give_up_at))
    except SlackApiError as e:
        delay = RETRY_DELAY_SECONDS if e.retry_after is None else e.retry_after
        if not e.can_retry or delay >= give_up_at - time.monotonic():
            raise
    time.sleep(delay)
    return send(time_left(give_up_at))


def _load_token() -> str:
    token = load_slackbot_auth().get("SLACK_BOT_TOKEN")
    if not token:
        raise ConfigError("SLACK_BOT_TOKEN is not set")
    # http.client quotes the whole header, token included, when it rejects a bad character.
    if not isinstance(token, str) or not token.isascii() or not token.isprintable() or " " in token:
        raise ConfigError("SLACK_BOT_TOKEN contains spaces or other invalid characters")
    return token


def _send(method: str, request: urllib.request.Request, timeout: float) -> tuple[dict[str, Any], Any]:
    body, headers = _open(method, request, timeout)
    try:
        result = json.loads(body)
        code = "" if result.get("ok") else str(result.get("error", "unknown_error"))
    except (ValueError, AttributeError) as e:
        raise SlackApiError(f"{method}: Slack's reply was not valid JSON", outcome_unknown=True) from e
    if not code:
        return result, headers

    message = f"{method}: {code}"
    needed = str(result.get("needed") or "")
    if code == "missing_scope":
        needed = needed or _header(headers, "X-Accepted-OAuth-Scopes")
        granted = str(result.get("provided") or "") or _header(headers, "X-OAuth-Scopes")
        message += f" (needed: {needed or 'unknown'}; granted: {granted or 'unknown'})"
    retry_after = _retry_after(headers) if code in RATE_LIMIT_CODES else None
    raise SlackApiError(message, code=code, needed=needed, retry_after=retry_after,
                        can_retry=retry_after is not None, outcome_unknown=code in SERVER_ERROR_CODES)


def _open(what: str, request: urllib.request.Request, timeout: float) -> tuple[bytes, Any]:
    """Send a request, turning every kind of failure into a SlackApiError."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read(), getattr(response, "headers", None)
    except urllib.error.HTTPError as e:
        e.close()
        if e.code == 429:
            retry_after = _retry_after(e.headers)
            raise SlackApiError(f"{what}: ratelimited (retry after: {retry_after})", code="ratelimited",
                                retry_after=retry_after, can_retry=retry_after is not None) from e
        raise SlackApiError(f"{what}: HTTP {e.code}", outcome_unknown=e.code >= 500) from e
    except urllib.error.URLError as e:
        # urllib raises URLError only while connecting or sending, so Slack never got the whole request.
        is_bad_certificate = isinstance(e.reason, ssl.SSLCertVerificationError)
        raise SlackApiError(f"{what}: could not connect: {e.reason}", network=True,
                            can_retry=not is_bad_certificate) from e
    except (OSError, http.client.HTTPException) as e:
        # The request was sent, but the reply was late or cut off.
        raise SlackApiError(f"{what}: no reply: {type(e).__name__}: {e}", network=True,
                            outcome_unknown=True) from e


def _header(headers: Any, name: str) -> str:
    return (headers.get(name) or "") if headers is not None else ""


def _retry_after(headers: Any) -> float | None:
    value = _header(headers, "Retry-After")
    return float(value) if value.isascii() and value.isdigit() else None


def _split_scopes(value: str) -> set[str]:
    return {scope.strip() for scope in value.split(",") if scope.strip()}


def send_file_to_user(user_id: str, filename: str, content: bytes, comment: str = "") -> None:
    """DM a file to a user. Requires the files:write and im:write bot scopes.

    All four requests share one deadline, so the command can still reply in time.
    """
    give_up_at = time.monotonic() + min(TIMEOUT_SECONDS, deadline.remaining())
    channel_id = call("conversations.open", time_left(give_up_at), users=user_id)["channel"]["id"]
    upload = call("files.getUploadURLExternal", time_left(give_up_at), filename=filename, length=len(content))
    _open("file upload", urllib.request.Request(upload["upload_url"], data=content, method="POST"),
          time_left(give_up_at))
    call(
        "files.completeUploadExternal",
        time_left(give_up_at),
        files=json.dumps([{"id": upload["file_id"], "title": filename}]),
        channel_id=channel_id,
        initial_comment=comment,
    )
