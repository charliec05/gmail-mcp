"""Gmail API client — wraps all email operations for a single account."""

import base64
import email as email_lib
import email.mime.multipart
import email.mime.text
from dataclasses import dataclass, field
from typing import Optional

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from auth import load_credentials
from config import LABEL_INBOX, MAX_RESULTS_DEFAULT, MAX_RESULTS_LIMIT


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class EmailSummary:
    message_id: str
    thread_id: str
    subject: str
    sender: str
    recipient: str
    snippet: str
    date: str
    labels: list[str]
    is_unread: bool


@dataclass
class EmailDetail(EmailSummary):
    body_plain: str = ""
    body_html: str = ""
    attachments: list[dict] = field(default_factory=list)  # {filename, mime_type, size}


@dataclass
class LabelInfo:
    label_id: str
    name: str
    messages_total: int
    messages_unread: int
    label_type: str  # "system" | "user"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _decode_body(part: dict) -> str:
    data = part.get("body", {}).get("data", "")
    if not data:
        return ""
    return base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")


def _extract_parts(payload: dict) -> tuple[str, str, list[dict]]:
    """Recursively extract plain text, HTML, and attachment metadata."""
    plain, html, attachments = "", "", []
    mime = payload.get("mimeType", "")

    if mime == "text/plain":
        plain = _decode_body(payload)
    elif mime == "text/html":
        html = _decode_body(payload)
    elif mime.startswith("multipart/"):
        for part in payload.get("parts", []):
            p, h, a = _extract_parts(part)
            plain += p
            html += h
            attachments += a
    else:
        filename = payload.get("filename", "")
        if filename:
            body = payload.get("body", {})
            attachments.append({
                "filename": filename,
                "mime_type": mime,
                "size": body.get("size", 0),
                "attachment_id": body.get("attachmentId", ""),
            })

    return plain, html, attachments


def _header(headers: list[dict], name: str) -> str:
    name_lower = name.lower()
    for h in headers:
        if h["name"].lower() == name_lower:
            return h["value"]
    return ""


def _parse_summary(msg: dict) -> EmailSummary:
    headers = msg.get("payload", {}).get("headers", [])
    labels = msg.get("labelIds", [])
    return EmailSummary(
        message_id=msg["id"],
        thread_id=msg["threadId"],
        subject=_header(headers, "Subject") or "(no subject)",
        sender=_header(headers, "From"),
        recipient=_header(headers, "To"),
        snippet=msg.get("snippet", ""),
        date=_header(headers, "Date"),
        labels=labels,
        is_unread="UNREAD" in labels,
    )


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

class GmailClient:
    def __init__(self, account_id: str):
        creds = load_credentials(account_id)
        if creds is None:
            raise PermissionError(
                f"No valid credentials for account '{account_id}'. "
                "Use add_account to authenticate first."
            )
        self._svc = build("gmail", "v1", credentials=creds)
        self._user = "me"

    # ------------------------------------------------------------------
    # List / search
    # ------------------------------------------------------------------

    def list_emails(
        self,
        label_ids: Optional[list[str]] = None,
        max_results: int = MAX_RESULTS_DEFAULT,
        page_token: Optional[str] = None,
    ) -> tuple[list[EmailSummary], Optional[str]]:
        """Return emails from the given labels (default: INBOX)."""
        max_results = min(max_results, MAX_RESULTS_LIMIT)
        if label_ids is None:
            label_ids = [LABEL_INBOX]
        kwargs = dict(userId=self._user, labelIds=label_ids, maxResults=max_results)
        if page_token:
            kwargs["pageToken"] = page_token

        resp = self._svc.users().messages().list(**kwargs).execute()
        messages = resp.get("messages", [])
        next_token = resp.get("nextPageToken")

        summaries = []
        for m in messages:
            full = self._svc.users().messages().get(
                userId=self._user, id=m["id"], format="metadata",
                metadataHeaders=["Subject", "From", "To", "Date"],
            ).execute()
            summaries.append(_parse_summary(full))

        return summaries, next_token

    def search_emails(
        self,
        query: str,
        max_results: int = MAX_RESULTS_DEFAULT,
        page_token: Optional[str] = None,
    ) -> tuple[list[EmailSummary], Optional[str]]:
        """Search using Gmail query syntax (e.g. 'from:boss@co.com after:2024/1/1')."""
        max_results = min(max_results, MAX_RESULTS_LIMIT)
        kwargs = dict(userId=self._user, q=query, maxResults=max_results)
        if page_token:
            kwargs["pageToken"] = page_token

        resp = self._svc.users().messages().list(**kwargs).execute()
        messages = resp.get("messages", [])
        next_token = resp.get("nextPageToken")

        summaries = []
        for m in messages:
            full = self._svc.users().messages().get(
                userId=self._user, id=m["id"], format="metadata",
                metadataHeaders=["Subject", "From", "To", "Date"],
            ).execute()
            summaries.append(_parse_summary(full))

        return summaries, next_token

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def get_email(self, message_id: str) -> EmailDetail:
        msg = self._svc.users().messages().get(
            userId=self._user, id=message_id, format="full"
        ).execute()
        summary = _parse_summary(msg)
        plain, html, attachments = _extract_parts(msg.get("payload", {}))
        return EmailDetail(
            **summary.__dict__,
            body_plain=plain,
            body_html=html,
            attachments=attachments,
        )

    def get_thread(self, thread_id: str) -> list[EmailDetail]:
        thread = self._svc.users().threads().get(
            userId=self._user, id=thread_id, format="full"
        ).execute()
        details = []
        for msg in thread.get("messages", []):
            summary = _parse_summary(msg)
            plain, html, attachments = _extract_parts(msg.get("payload", {}))
            details.append(EmailDetail(
                **summary.__dict__,
                body_plain=plain,
                body_html=html,
                attachments=attachments,
            ))
        return details

    # ------------------------------------------------------------------
    # Send / draft
    # ------------------------------------------------------------------

    def send_email(
        self,
        to: str,
        subject: str,
        body: str,
        cc: str = "",
        bcc: str = "",
        reply_to_message_id: Optional[str] = None,
        html: bool = False,
    ) -> dict:
        """Send an email. Returns {'id': ..., 'threadId': ...}."""
        msg = email_lib.mime.multipart.MIMEMultipart("alternative")
        msg["To"] = to
        msg["Subject"] = subject
        if cc:
            msg["Cc"] = cc
        if bcc:
            msg["Bcc"] = bcc

        mime_type = "html" if html else "plain"
        msg.attach(email_lib.mime.text.MIMEText(body, mime_type))

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        body_payload: dict = {"raw": raw}

        if reply_to_message_id:
            original = self._svc.users().messages().get(
                userId=self._user, id=reply_to_message_id, format="metadata",
                metadataHeaders=["References", "Message-ID"],
            ).execute()
            hdrs = original.get("payload", {}).get("headers", [])
            refs = _header(hdrs, "References") + " " + _header(hdrs, "Message-ID")
            msg["References"] = refs.strip()
            body_payload["threadId"] = original["threadId"]

        return self._svc.users().messages().send(
            userId=self._user, body=body_payload
        ).execute()

    def create_draft(
        self,
        to: str,
        subject: str,
        body: str,
        cc: str = "",
        html: bool = False,
    ) -> dict:
        """Save a draft. Returns {'id': ..., 'message': {...}}."""
        msg = email_lib.mime.multipart.MIMEMultipart("alternative")
        msg["To"] = to
        msg["Subject"] = subject
        if cc:
            msg["Cc"] = cc
        mime_type = "html" if html else "plain"
        msg.attach(email_lib.mime.text.MIMEText(body, mime_type))

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        return self._svc.users().drafts().create(
            userId=self._user, body={"message": {"raw": raw}}
        ).execute()

    # ------------------------------------------------------------------
    # Modify (archive, labels, trash)
    # ------------------------------------------------------------------

    def archive_email(self, message_id: str) -> dict:
        """Remove INBOX label — equivalent to Gmail's archive."""
        return self._svc.users().messages().modify(
            userId=self._user,
            id=message_id,
            body={"removeLabelIds": [LABEL_INBOX]},
        ).execute()

    def trash_email(self, message_id: str) -> dict:
        return self._svc.users().messages().trash(
            userId=self._user, id=message_id
        ).execute()

    def mark_read(self, message_id: str) -> dict:
        return self._svc.users().messages().modify(
            userId=self._user,
            id=message_id,
            body={"removeLabelIds": ["UNREAD"]},
        ).execute()

    def mark_unread(self, message_id: str) -> dict:
        return self._svc.users().messages().modify(
            userId=self._user,
            id=message_id,
            body={"addLabelIds": ["UNREAD"]},
        ).execute()

    def add_label(self, message_id: str, label_id: str) -> dict:
        return self._svc.users().messages().modify(
            userId=self._user,
            id=message_id,
            body={"addLabelIds": [label_id]},
        ).execute()

    def remove_label(self, message_id: str, label_id: str) -> dict:
        return self._svc.users().messages().modify(
            userId=self._user,
            id=message_id,
            body={"removeLabelIds": [label_id]},
        ).execute()

    # ------------------------------------------------------------------
    # Labels
    # ------------------------------------------------------------------

    def list_labels(self) -> list[LabelInfo]:
        resp = self._svc.users().labels().list(userId=self._user).execute()
        result = []
        for lbl in resp.get("labels", []):
            detail = self._svc.users().labels().get(
                userId=self._user, id=lbl["id"]
            ).execute()
            result.append(LabelInfo(
                label_id=detail["id"],
                name=detail["name"],
                messages_total=detail.get("messagesTotal", 0),
                messages_unread=detail.get("messagesUnread", 0),
                label_type=detail.get("type", "user"),
            ))
        return result

    def create_label(self, name: str) -> LabelInfo:
        resp = self._svc.users().labels().create(
            userId=self._user, body={"name": name}
        ).execute()
        return LabelInfo(
            label_id=resp["id"],
            name=resp["name"],
            messages_total=0,
            messages_unread=0,
            label_type="user",
        )
