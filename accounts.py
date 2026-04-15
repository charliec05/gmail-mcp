"""Persistent account registry — maps account IDs to metadata."""

import json
from dataclasses import asdict, dataclass
from typing import Optional

from config import ACCOUNTS_FILE


@dataclass
class AccountInfo:
    account_id: str      # user-chosen alias, e.g. "work" or "personal"
    email: str           # discovered from OAuth userinfo
    added_at: str        # ISO-8601 timestamp


def _load() -> dict[str, dict]:
    if not ACCOUNTS_FILE.exists():
        return {}
    try:
        return json.loads(ACCOUNTS_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def _save(data: dict[str, dict]) -> None:
    ACCOUNTS_FILE.write_text(json.dumps(data, indent=2))


def list_accounts() -> list[AccountInfo]:
    return [AccountInfo(**v) for v in _load().values()]


def get_account(account_id: str) -> Optional[AccountInfo]:
    data = _load()
    entry = data.get(account_id)
    return AccountInfo(**entry) if entry else None


def register_account(account_id: str, email: str) -> AccountInfo:
    from datetime import datetime, timezone
    data = _load()
    info = AccountInfo(
        account_id=account_id,
        email=email,
        added_at=datetime.now(timezone.utc).isoformat(),
    )
    data[account_id] = asdict(info)
    _save(data)
    return info


def remove_account(account_id: str) -> bool:
    data = _load()
    if account_id not in data:
        return False
    del data[account_id]
    _save(data)
    return True
