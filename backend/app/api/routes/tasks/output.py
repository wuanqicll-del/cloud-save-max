import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.task_savepath_snapshot import TaskSavepathSnapshot
from app.schemas.task import TaskExecutionOut, TaskOut
from app.services.drama.activity import drama_stage
from app.services.drama.progress import build_drama_update_progress
from app.services.drama.tmdb_status import load_tmdb_maps, tmdb_cache_key, tmdb_ended


def execution_out(item) -> TaskExecutionOut:
    return TaskExecutionOut(
        id=item.id,
        task_id=item.task_id,
        status=item.status,
        started_at=item.started_at,
        finished_at=getattr(item, 'finished_at', None),
        tree_summary=getattr(item, 'tree_summary', None),
        message=item.message,
        stage=getattr(item, "stage", None),
        run_log=getattr(item, "run_log", None),
        adapter_snapshot=json.loads(item.adapter_snapshot) if getattr(item, 'adapter_snapshot', None) else {},
        plugins_snapshot=json.loads(item.plugins_snapshot) if getattr(item, 'plugins_snapshot', None) else [],
    )


def task_out(
    db: Session,
    item,
    *,
    executions: list | None = None,
    tmdb_status_map: dict[tuple[str, int], str | None] | None = None,
    tmdb_payload_map: dict[tuple[str, int], dict[str, object] | None] | None = None,
    tmdb_image_map: dict[tuple[str, int], tuple[str | None, str | None]] | None = None,
    snapshot_map: dict[str, TaskSavepathSnapshot] | None = None,
) -> TaskOut:
    from app.services.aggregate.sync import public_progress
    extra = json.loads(item.extra_json or '{}')
    pending = extra.pop('_aggregate_pending', None)
    if executions is None:
        executions = sorted(item.executions, key=lambda x: x.started_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)

    tmdb_status: str | None = None
    tmdb_is_ended: bool | None = None
    poster_path = backdrop_path = None
    drama_update_progress = None
    key = tmdb_cache_key(item)
    if key is not None:
        if tmdb_status_map is None:
            tmdb_status_map, tmdb_payload_map, tmdb_image_map = load_tmdb_maps(db, [item])
        tmdb_status = tmdb_status_map.get(key)
        if tmdb_image_map:
            poster_path, backdrop_path = tmdb_image_map.get(key, (None, None))
        if key[0] == "tv" and tmdb_status is not None:
            details = tmdb_payload_map.get(key) if tmdb_payload_map and item.task_type == "drama" else None
            tmdb_is_ended = tmdb_ended(tmdb_status, details)
        if (
            key[0] == "tv"
            and str(getattr(item, "task_type", "") or "") == "drama"
            and isinstance(tmdb_payload_map, dict)
            and isinstance(snapshot_map, dict)
        ):
            snapshot = snapshot_map.get(str(getattr(item, "task_uid", "") or "").strip())
            if snapshot:
                drama_update_progress = build_drama_update_progress(
                    tmdb_details=tmdb_payload_map.get(key),
                    snapshot=snapshot,
                )
    elif str(getattr(item, "task_type", "") or "") == "drama" and isinstance(snapshot_map, dict):
        # 没有TMDB的追剧任务，也构建进度信息
        snapshot = snapshot_map.get(str(getattr(item, "task_uid", "") or "").strip())
        if snapshot:
            drama_update_progress = build_drama_update_progress(
                tmdb_details=None,
                snapshot=snapshot,
            )

    return TaskOut(
        id=item.id,
        task_uid=item.task_uid,
        task_type=item.task_type,
        taskname=item.taskname,
        shareurl=item.shareurl,
        savepath=item.savepath,
        pattern=item.pattern,
        replace=item.replace,
        ignore_extension=item.ignore_extension,
        account_name=item.account_name,
        tmdb_id=getattr(item, "tmdb_id", None),
        tmdb_media_type=getattr(item, "tmdb_media_type", None),
        tmdb_status=tmdb_status,
        tmdb_is_ended=tmdb_is_ended,
        poster_path=poster_path,
        backdrop_path=backdrop_path,
        drama_update_progress=drama_update_progress,
        drama_stage=drama_stage(item.task_uid, pending) if item.task_type == 'drama' else None,
        aggregate_progress=public_progress(db, pending),
        enabled=item.enabled,
        addition=json.loads(item.addition_json) if item.addition_json else {},
        extra=extra,
        executions=[execution_out(x) for x in executions[:3]],
        created_at=item.created_at,
        updated_at=item.updated_at,
    )
