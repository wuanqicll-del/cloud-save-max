from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from .authors import filter_blocked_sharers, get_quark_share_author
from .sources import list_sources, update_source as _update_source
from .suggestions import SearchOutcome, cache_clear, fetch_task_suggestions

__all__ = [
    "SearchOutcome", "cache_clear", "fetch_task_suggestions", "filter_blocked_sharers",
    "get_quark_share_author", "list_sources", "save_source",
]


def save_source(db: Session, key: str, payload: dict[str, Any], *, audit: Callable[[str], None] | None = None) -> None:
    row = _update_source(db, key, payload)
    if audit is not None:
        audit(row.key)
    db.commit()
    # Disconnect in-flight writers only after the new configuration is durable.
    cache_clear()
