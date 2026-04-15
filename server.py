#!/usr/bin/env python3
"""
Multi-account Gmail MCP server.

Exposes the following tools to Claude:
  Account management:   list_accounts, add_account, remove_account
  Email listing:        list_emails, search_emails
  Email reading:        read_email, read_thread
  Sending / drafts:     send_email, create_draft
  Modifications:        archive_email, trash_email, mark_read, mark_unread
  Label management:     list_labels, create_label, add_label_to_email,
                        remove_label_from_email

Run with:
  python server.py
or register in Claude Code via claude mcp add.
"""

import dataclasses
import json
import sys
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolResult,
    TextContent,
    Tool,
)

import accounts as account_store
import auth as auth_module
from gmail_client import GmailClient

app = Server("gmail-multi-account")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ok(data: Any) -> CallToolResult:
    text = json.dumps(data, indent=2, default=str)
    return CallToolResult(content=[TextContent(type="text", text=text)])


def _err(msg: str) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=f"ERROR: {msg}")],
        isError=True,
    )


def _client(account_id: str) -> GmailClient:
    info = account_store.get_account(account_id)
    if info is None:
        raise ValueError(f"Unknown account '{account_id}'. Use list_accounts to see available accounts.")
    return GmailClient(account_id)


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------

TOOLS = [
    # ── Account management ──────────────────────────────────────────────
    Tool(
        name="list_accounts",
        description=(
            "List all connected Gmail accounts with their aliases and email addresses. "
            "Use this first to see which accounts are available."
        ),
        inputSchema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="add_account",
        description=(
            "Connect a new Gmail account via OAuth2 browser flow. "
            "Provide a short alias (e.g. 'work', 'personal') to identify the account. "
            "This will open a browser window for Google sign-in."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {
                    "type": "string",
                    "description": "Short alias for this account (e.g. 'work', 'personal', 'gmail1').",
                },
                "port": {
                    "type": "integer",
                    "description": "Local port for the OAuth callback server (default 8080).",
                    "default": 8080,
                },
            },
            "required": ["account_id"],
        },
    ),
    Tool(
        name="remove_account",
        description="Disconnect a Gmail account and delete its stored credentials.",
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "Account alias to remove."},
            },
            "required": ["account_id"],
        },
    ),

    # ── Email listing ────────────────────────────────────────────────────
    Tool(
        name="list_emails",
        description=(
            "List emails from a Gmail account. Defaults to the INBOX. "
            "Optionally filter by label IDs. Returns summaries with subject, sender, date, snippet."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "Account alias."},
                "label_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Gmail label IDs to filter by (e.g. ['INBOX'], ['SENT'], ['UNREAD']). Defaults to INBOX.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum number of emails to return (1-100, default 20).",
                    "default": 20,
                },
                "page_token": {
                    "type": "string",
                    "description": "Token from a previous response to fetch the next page.",
                },
            },
            "required": ["account_id"],
        },
    ),
    Tool(
        name="search_emails",
        description=(
            "Search emails using Gmail query syntax. "
            "Examples: 'from:boss@company.com', 'subject:invoice after:2024/1/1', "
            "'is:unread label:work', 'has:attachment larger:5mb'."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "Account alias."},
                "query": {
                    "type": "string",
                    "description": "Gmail search query string.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum number of results (1-100, default 20).",
                    "default": 20,
                },
                "page_token": {
                    "type": "string",
                    "description": "Token from a previous response to fetch the next page.",
                },
            },
            "required": ["account_id", "query"],
        },
    ),

    # ── Email reading ────────────────────────────────────────────────────
    Tool(
        name="read_email",
        description=(
            "Read the full content of a specific email by its message ID. "
            "Returns subject, sender, body (plain text and HTML), labels, and attachment list."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "Account alias."},
                "message_id": {"type": "string", "description": "Gmail message ID."},
            },
            "required": ["account_id", "message_id"],
        },
    ),
    Tool(
        name="read_thread",
        description=(
            "Read all messages in a Gmail thread. "
            "Useful for viewing an entire conversation in order."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "Account alias."},
                "thread_id": {"type": "string", "description": "Gmail thread ID."},
            },
            "required": ["account_id", "thread_id"],
        },
    ),

    # ── Send / drafts ────────────────────────────────────────────────────
    Tool(
        name="send_email",
        description=(
            "Send an email from a connected Gmail account. "
            "Supports plain text or HTML body. "
            "Provide reply_to_message_id to reply within an existing thread."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "Account alias to send from."},
                "to": {"type": "string", "description": "Recipient email address(es), comma-separated."},
                "subject": {"type": "string", "description": "Email subject."},
                "body": {"type": "string", "description": "Email body text."},
                "cc": {"type": "string", "description": "CC recipients, comma-separated (optional)."},
                "bcc": {"type": "string", "description": "BCC recipients, comma-separated (optional)."},
                "html": {
                    "type": "boolean",
                    "description": "Set to true if body is HTML (default: false, plain text).",
                    "default": False,
                },
                "reply_to_message_id": {
                    "type": "string",
                    "description": "Message ID to reply to (keeps thread context).",
                },
            },
            "required": ["account_id", "to", "subject", "body"],
        },
    ),
    Tool(
        name="create_draft",
        description="Save an email as a draft in the specified Gmail account.",
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string", "description": "Account alias."},
                "to": {"type": "string", "description": "Recipient email address(es)."},
                "subject": {"type": "string", "description": "Email subject."},
                "body": {"type": "string", "description": "Email body."},
                "cc": {"type": "string", "description": "CC recipients (optional)."},
                "html": {"type": "boolean", "description": "True if body is HTML.", "default": False},
            },
            "required": ["account_id", "to", "subject", "body"],
        },
    ),

    # ── Modifications ────────────────────────────────────────────────────
    Tool(
        name="archive_email",
        description="Archive an email (remove from INBOX without deleting).",
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string"},
                "message_id": {"type": "string", "description": "Gmail message ID."},
            },
            "required": ["account_id", "message_id"],
        },
    ),
    Tool(
        name="trash_email",
        description="Move an email to the Trash.",
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string"},
                "message_id": {"type": "string"},
            },
            "required": ["account_id", "message_id"],
        },
    ),
    Tool(
        name="mark_read",
        description="Mark an email as read.",
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string"},
                "message_id": {"type": "string"},
            },
            "required": ["account_id", "message_id"],
        },
    ),
    Tool(
        name="mark_unread",
        description="Mark an email as unread.",
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string"},
                "message_id": {"type": "string"},
            },
            "required": ["account_id", "message_id"],
        },
    ),

    # ── Label management ─────────────────────────────────────────────────
    Tool(
        name="list_labels",
        description=(
            "List all labels (system and user-created) in a Gmail account. "
            "Returns label IDs needed for list_emails and label operations."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string"},
            },
            "required": ["account_id"],
        },
    ),
    Tool(
        name="create_label",
        description="Create a new user label in the specified Gmail account.",
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string"},
                "name": {"type": "string", "description": "Label name to create."},
            },
            "required": ["account_id", "name"],
        },
    ),
    Tool(
        name="add_label_to_email",
        description="Apply a label to an email.",
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string"},
                "message_id": {"type": "string"},
                "label_id": {"type": "string", "description": "Label ID (from list_labels)."},
            },
            "required": ["account_id", "message_id", "label_id"],
        },
    ),
    Tool(
        name="remove_label_from_email",
        description="Remove a label from an email.",
        inputSchema={
            "type": "object",
            "properties": {
                "account_id": {"type": "string"},
                "message_id": {"type": "string"},
                "label_id": {"type": "string", "description": "Label ID to remove."},
            },
            "required": ["account_id", "message_id", "label_id"],
        },
    ),
]


# ---------------------------------------------------------------------------
# Tool list handler
# ---------------------------------------------------------------------------

@app.list_tools()
async def list_tools() -> list[Tool]:
    return TOOLS


# ---------------------------------------------------------------------------
# Tool call dispatcher
# ---------------------------------------------------------------------------

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> CallToolResult:
    try:
        return await _dispatch(name, arguments)
    except ValueError as e:
        return _err(str(e))
    except PermissionError as e:
        return _err(str(e))
    except FileNotFoundError as e:
        return _err(str(e))
    except Exception as e:
        return _err(f"Unexpected error ({type(e).__name__}): {e}")


async def _dispatch(name: str, args: dict) -> CallToolResult:
    # ── Account management ──────────────────────────────────────────────
    if name == "list_accounts":
        accs = account_store.list_accounts()
        if not accs:
            return _ok({"accounts": [], "hint": "Use add_account to connect a Gmail account."})
        return _ok({"accounts": [dataclasses.asdict(a) for a in accs]})

    if name == "add_account":
        account_id = args["account_id"]
        port = args.get("port", 8080)
        if account_store.get_account(account_id):
            return _err(f"Account '{account_id}' already exists. Use remove_account first.")
        _, email = auth_module.run_oauth_flow(account_id, port=port)
        info = account_store.register_account(account_id, email)
        return _ok({"status": "connected", "account": dataclasses.asdict(info)})

    if name == "remove_account":
        account_id = args["account_id"]
        auth_module.revoke_credentials(account_id)
        removed = account_store.remove_account(account_id)
        if not removed:
            return _err(f"Account '{account_id}' not found.")
        return _ok({"status": "removed", "account_id": account_id})

    # ── Email listing ────────────────────────────────────────────────────
    if name == "list_emails":
        client = _client(args["account_id"])
        summaries, next_token = client.list_emails(
            label_ids=args.get("label_ids"),
            max_results=args.get("max_results", 20),
            page_token=args.get("page_token"),
        )
        return _ok({
            "emails": [dataclasses.asdict(s) for s in summaries],
            "next_page_token": next_token,
            "count": len(summaries),
        })

    if name == "search_emails":
        client = _client(args["account_id"])
        summaries, next_token = client.search_emails(
            query=args["query"],
            max_results=args.get("max_results", 20),
            page_token=args.get("page_token"),
        )
        return _ok({
            "emails": [dataclasses.asdict(s) for s in summaries],
            "next_page_token": next_token,
            "count": len(summaries),
        })

    # ── Email reading ────────────────────────────────────────────────────
    if name == "read_email":
        client = _client(args["account_id"])
        detail = client.get_email(args["message_id"])
        return _ok(dataclasses.asdict(detail))

    if name == "read_thread":
        client = _client(args["account_id"])
        messages = client.get_thread(args["thread_id"])
        return _ok({
            "thread_id": args["thread_id"],
            "messages": [dataclasses.asdict(m) for m in messages],
            "count": len(messages),
        })

    # ── Send / drafts ────────────────────────────────────────────────────
    if name == "send_email":
        client = _client(args["account_id"])
        result = client.send_email(
            to=args["to"],
            subject=args["subject"],
            body=args["body"],
            cc=args.get("cc", ""),
            bcc=args.get("bcc", ""),
            reply_to_message_id=args.get("reply_to_message_id"),
            html=args.get("html", False),
        )
        return _ok({"status": "sent", "message_id": result["id"], "thread_id": result.get("threadId")})

    if name == "create_draft":
        client = _client(args["account_id"])
        result = client.create_draft(
            to=args["to"],
            subject=args["subject"],
            body=args["body"],
            cc=args.get("cc", ""),
            html=args.get("html", False),
        )
        return _ok({"status": "draft_saved", "draft_id": result["id"]})

    # ── Modifications ────────────────────────────────────────────────────
    if name == "archive_email":
        client = _client(args["account_id"])
        client.archive_email(args["message_id"])
        return _ok({"status": "archived", "message_id": args["message_id"]})

    if name == "trash_email":
        client = _client(args["account_id"])
        client.trash_email(args["message_id"])
        return _ok({"status": "trashed", "message_id": args["message_id"]})

    if name == "mark_read":
        client = _client(args["account_id"])
        client.mark_read(args["message_id"])
        return _ok({"status": "marked_read", "message_id": args["message_id"]})

    if name == "mark_unread":
        client = _client(args["account_id"])
        client.mark_unread(args["message_id"])
        return _ok({"status": "marked_unread", "message_id": args["message_id"]})

    # ── Label management ─────────────────────────────────────────────────
    if name == "list_labels":
        client = _client(args["account_id"])
        labels = client.list_labels()
        return _ok({"labels": [dataclasses.asdict(l) for l in labels]})

    if name == "create_label":
        client = _client(args["account_id"])
        label = client.create_label(args["name"])
        return _ok({"status": "created", "label": dataclasses.asdict(label)})

    if name == "add_label_to_email":
        client = _client(args["account_id"])
        client.add_label(args["message_id"], args["label_id"])
        return _ok({"status": "label_added", "message_id": args["message_id"], "label_id": args["label_id"]})

    if name == "remove_label_from_email":
        client = _client(args["account_id"])
        client.remove_label(args["message_id"], args["label_id"])
        return _ok({"status": "label_removed", "message_id": args["message_id"], "label_id": args["label_id"]})

    return _err(f"Unknown tool: {name}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
