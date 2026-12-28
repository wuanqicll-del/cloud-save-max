"""Durable receipts for confirmed copies, independent of the bounded event log."""

from __future__ import annotations

import json

from sqlalchemy import text

from app.db.session import SessionLocal


def discard_sync_cleanup(db, uid: str) -> None:
    db.execute(text('DELETE FROM sync_source_cleanup WHERE sync_uid = :uid'), {'uid': uid})


def discard_drama_cleanup(db, uid: str) -> None:
    db.execute(text('DELETE FROM sync_source_cleanup WHERE owner_uid = :uid'), {'uid': uid})


class CleanupQueue:
    def __init__(self, sync_uid, source, target, drama_uids):
        self.key = {'uid': sync_uid, 'endpoints': json.dumps([source.type, source.path, target.type, target.path])}
        self.owners = set(drama_uids or ()) or {''}

    def record(self, rel: str, size: int, modified: float) -> None:
        # Commit before progress callbacks, which can block on a remote service.
        with SessionLocal() as db:
            params = {**self.key, 'rel': rel, 'size': size, 'modified': modified}
            db.execute(text('DELETE FROM sync_source_cleanup WHERE sync_uid = :uid AND rel_path = :rel'), params)
            for owner in self.owners:
                db.execute(text('''INSERT INTO sync_source_cleanup
                    (sync_uid, owner_uid, rel_path, endpoints, size, modified_at)
                    SELECT :uid, :owner, :rel, :endpoints, :size, :modified
                    WHERE EXISTS (SELECT 1 FROM sync_tasks WHERE uid = :uid)
                      AND (:owner = '' OR EXISTS (SELECT 1 FROM tasks WHERE task_uid = :owner))'''),
                    {**params, 'owner': owner})
            db.commit()

    def pending(self) -> dict[str, tuple[int, float]]:
        with SessionLocal() as db:
            rows = db.execute(text('''SELECT rel_path, size, modified_at FROM sync_source_cleanup
                WHERE sync_uid = :uid AND endpoints = :endpoints'''), self.key)
            return {rel: (size, modified) for rel, size, modified in rows}

    def forget(self, paths) -> None:
        if not paths:
            return
        with SessionLocal() as db:
            db.execute(text('''DELETE FROM sync_source_cleanup
                WHERE sync_uid = :uid AND endpoints = :endpoints AND rel_path = :rel'''),
                [{**self.key, 'rel': rel} for rel in paths])
            db.commit()
