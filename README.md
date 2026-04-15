# gmail-mcp

A local, multi-account Gmail MCP server that gives Claude natural-language access to your Gmail inboxes — search, read, send, archive, and manage labels across as many accounts as you need.

Everything runs on your machine. Your emails never leave your computer except through direct calls to Google's own Gmail API.

## Features

- **Multiple accounts** — connect any number of Gmail accounts under short aliases (`work`, `personal`, etc.)
- **Search** — full Gmail query syntax (`from:boss@co.com after:2024/1/1 has:attachment`)
- **Read** — full email body (plain text + HTML) and thread view
- **Send & draft** — send from any account, reply within a thread, or save drafts
- **Archive / trash** — keep your inbox clean without leaving Claude
- **Label management** — list, create, apply, and remove labels

## Tools exposed to Claude

| Tool | What it does |
|------|-------------|
| `list_accounts` | Show all connected accounts |
| `add_account` | Connect a new Gmail account via OAuth |
| `remove_account` | Disconnect an account |
| `list_emails` | List emails by label (INBOX, SENT, UNREAD, …) |
| `search_emails` | Search using Gmail query syntax |
| `read_email` | Full email content |
| `read_thread` | Entire conversation thread |
| `send_email` | Send from any connected account |
| `create_draft` | Save a draft |
| `archive_email` | Archive (remove from inbox, keep the email) |
| `trash_email` | Move to trash |
| `mark_read` / `mark_unread` | Toggle read state |
| `list_labels` | All labels with message counts |
| `create_label` | Create a new label |
| `add_label_to_email` | Apply a label |
| `remove_label_from_email` | Remove a label |

## Project structure

```
gmail-mcp/
├── config.py          # OAuth scopes, data directory, constants
├── auth.py            # OAuth2 browser flow + token management
├── accounts.py        # Persistent account registry (local JSON)
├── gmail_client.py    # Gmail API wrapper
├── server.py          # MCP server — tool definitions and dispatch
└── requirements.txt
```

## Setup

### 1. Google Cloud credentials

1. Go to [console.cloud.google.com](https://console.cloud.google.com/)
2. Create a project → enable **Gmail API**
3. **APIs & Services → Credentials → Create Credentials → OAuth 2.0 Client ID**
   - Application type: **Desktop app**
   - Download the JSON file
4. Save it to `~/.gmail-mcp/credentials.json`
   (or set `GMAIL_MCP_CREDENTIALS=/your/path/credentials.json`)
5. On the **OAuth consent screen**, add your Gmail address(es) as test users

### 2. Install dependencies

Requires Python 3.10+.

```bash
pip install -r requirements.txt
```

### 3. Register with Claude Code

```bash
claude mcp add gmail-multi python "/absolute/path/to/gmail-mcp/server.py"
```

Restart Claude Code or run `/mcp` to reload.

### 4. Connect your accounts

In any Claude conversation:

> "Add my Gmail account with alias 'personal'"

Claude calls `add_account`, which opens a browser OAuth window. After you approve, the token is saved locally. Repeat for each account.

## Usage examples

```
Show me my unread emails in my work account
Search my personal inbox for receipts from Amazon in the last 30 days
Read the full email with ID <id> from my work account
Send an email from my work account to team@company.com — subject "Weekly update", body "..."
Archive message <id> in my personal account
List all labels in my work account
```

## Local data

All data is stored in `~/.gmail-mcp/`:

| File | Contents |
|------|----------|
| `credentials.json` | Google OAuth client secret (you provide this) |
| `accounts.json` | Account aliases and email addresses |
| `token_<alias>.json` | OAuth access + refresh tokens per account |

Tokens are refreshed automatically. Nothing is sent anywhere except Google's Gmail API.

## Security notes

- OAuth tokens are stored locally with file-system permissions only you control
- No credentials are logged or transmitted to third parties
- The OAuth consent screen requires explicit approval for each account
- To revoke access at any time: `remove_account` in Claude, or visit [Google Account Permissions](https://myaccount.google.com/permissions)

## Requirements

- Python 3.10+
- [Claude Code](https://claude.ai/code) with MCP support
- A Google Cloud project with Gmail API enabled

## License

MIT
