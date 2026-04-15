"""Configuration constants for the Gmail MCP server."""

import os
from pathlib import Path

# Directory where account tokens and credentials are stored
DATA_DIR = Path(os.environ.get("GMAIL_MCP_DATA_DIR", Path.home() / ".gmail-mcp"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

ACCOUNTS_FILE = DATA_DIR / "accounts.json"
CREDENTIALS_FILE = Path(os.environ.get("GMAIL_MCP_CREDENTIALS", DATA_DIR / "credentials.json"))

# OAuth scopes required for full Gmail access
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",  # archive, label, draft
    "https://www.googleapis.com/auth/gmail.labels",
    "https://www.googleapis.com/auth/userinfo.email",
    "openid",
]

# Gmail API limits
MAX_RESULTS_DEFAULT = 20
MAX_RESULTS_LIMIT = 100

# Label IDs used by Gmail
LABEL_INBOX = "INBOX"
LABEL_SENT = "SENT"
LABEL_TRASH = "TRASH"
LABEL_SPAM = "SPAM"
LABEL_UNREAD = "UNREAD"
LABEL_STARRED = "STARRED"
LABEL_ARCHIVE = "ARCHIVE"  # removing INBOX label achieves archiving
