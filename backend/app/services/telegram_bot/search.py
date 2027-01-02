from __future__ import annotations

from typing import Any, TYPE_CHECKING

from sqlalchemy.orm import Session

from app.schemas.task_browse import SharePreviewBatchIn
from app.services.media_discovery import tmdb_detail
from app.services.shares.batch import preview_share_batch
from app.services.telegram_bot import editor, shares, tasks
from app.services.telegram_bot.editor import TASK_FIELDS
from app.services.telegram_bot.formatters import (
    button,
    keyboard,
    nested_value as _get_nested,
    search_loading_message,
    search_results_keyboard,
    search_results_message,
    tmdb_loading_message,
    tmdb_results_keyboard,
    tmdb_results_message,
)
from app.services.telegram_bot.session_store import TelegramSessionData, load_session_data, save_session_data

if TYPE_CHECKING:
    from app.services.telegram_bot.handlers import TelegramBotHandler


def _tmdb_display_title(item: dict[str, Any]) -> str:
    media_type = str(item.get("media_type") or "").strip().lower()
    if media_type == "movie":
        return str(item.get("title") or item.get("original_title") or "").strip()
    return str(item.get("name") or item.get("original_name") or "").strip()


def _tmdb_display_date(item: dict[str, Any]) -> str:
    media_type = str(item.get("media_type") or "").strip().lower()
    if media_type == "movie":
        return str(item.get("release_date") or "").strip()
    return str(item.get("first_air_date") or "").strip()


def _tmdb_year(item: dict[str, Any]) -> str:
    raw = _tmdb_display_date(item)
    return raw[:4] if len(raw) >= 4 else ""


def _tmdb_standard_keyword(item: dict[str, Any]) -> str:
    title = _tmdb_display_title(item)
    year = _tmdb_year(item)
    media_type = str(item.get("media_type") or "").strip().lower()
    if media_type == "movie" and title and year:
        return f"{title} {year}"
    return title


def _tv_progress_text(detail: dict[str, Any]) -> str:
    if not isinstance(detail, dict) or not detail:
        return ""
    seasons = int(detail.get("number_of_seasons") or 0) or 0
    total = int(detail.get("number_of_episodes") or 0) or 0
    last = detail.get("last_episode_to_air") if isinstance(detail.get("last_episode_to_air"), dict) else {}
    last_season = int((last or {}).get("season_number") or 0) or 0
    last_episode = int((last or {}).get("episode_number") or 0) or 0
    parts: list[str] = []
    if seasons > 0:
        parts.append(f"季数:{seasons}")
    if total > 0:
        parts.append(f"总集:{total}")
    if last_season > 0 and last_episode > 0:
        parts.append(f"当前:S{last_season:02d}E{last_episode:02d}")
    return " · ".join(parts)


def _load_previews(db: Session, shareurls: list[str]) -> tuple[dict[str, Any], bool, bool]:
    changed = False
    preview_map: dict[str, Any] = {}
    batch_size = 50
    preview_failed = False
    for offset in range(0, len(shareurls), batch_size):
        chunk = shareurls[offset : offset + batch_size]
        try:
            batch_out, preview_changed = preview_share_batch(db, SharePreviewBatchIn(shareurls=chunk, account_name=None))
        except Exception:
            preview_failed = True
            continue
        if preview_changed:
            changed = True
        for row in batch_out.items or []:
            key = str(row.shareurl or "").strip()
            if key:
                preview_map[key] = row
    return preview_map, changed, preview_failed


def _mark_previews(items: list[dict[str, Any]], preview_map: dict[str, Any]) -> tuple[int, int]:
    ok_count = 0
    fail_count = 0
    for item in items:
        shareurl = str(item.get("shareurl") or "").strip()
        if not shareurl:
            continue
        preview_item = preview_map.get(shareurl)
        if preview_item is None:
            item["verify"] = False
            fail_count += 1
            continue
        item["verify"] = bool(preview_item.ok)
        item["pdir_fid"] = str(preview_item.pdir_fid or preview_item.resolved_pdir_fid or "") or None
        item["resolved_pdir_fid"] = str(preview_item.resolved_pdir_fid or preview_item.pdir_fid or "") or None
        item["latest_video"] = preview_item.latest_video.model_dump(mode="json") if preview_item.latest_video is not None else None
        item["suggested_account_name"] = str(preview_item.suggested_account_name or "") or None
        if item["verify"]:
            ok_count += 1
        else:
            fail_count += 1
    return ok_count, fail_count


def verify_resources(
    db: Session, items: list[dict[str, Any]], shareurls: list[str], message: str | None
) -> tuple[str | None, bool]:
    preview_map, changed, preview_failed = _load_previews(db, shareurls)
    ok_count, fail_count = _mark_previews(items, preview_map)

    def video_size(item: dict[str, Any]) -> int:
        return int((item.get("latest_video") or {}).get("size") or 0)

    items.sort(key=lambda x: (-video_size(x), str(x.get("taskname") or "")))
    max_size = video_size(items[0])
    for item in items:
        item["max_video"] = max_size > 0 and video_size(item) == max_size
    if ok_count or fail_count:
        extra = f"链接校验: 可用 {ok_count} / 不可用 {fail_count}"
        message = f"{message}; {extra}" if message else extra
    if preview_failed:
        extra = "部分链接校验失败，已跳过异常批次"
        message = f"{message}; {extra}" if message else extra
    return message, changed


def tmdb_result(db: Session, item: dict[str, Any], configured: bool) -> dict[str, Any]:
    row = dict(item)
    mt = str(row.get("media_type") or "").strip().lower()
    tid = int(row.get("id") or 0) or 0
    detail_data: dict[str, Any] = {}
    update_weekdays: list[int] = []
    episode_weekdays: list[int] = []
    if configured and mt in {"movie", "tv"} and tid > 0:
        try:
            _ok, detail_data, update_weekdays, episode_weekdays = tmdb_detail(db, media_type=mt, tmdb_id=tid)  # type: ignore[arg-type]
        except Exception:
            detail_data = {}
            update_weekdays = []
            episode_weekdays = []
    row["display_title"] = _tmdb_display_title(row)
    row["display_date"] = _tmdb_display_date(row)
    row["standard_keyword"] = _tmdb_standard_keyword(row)
    row["detail"] = detail_data
    row["progress_text"] = _tv_progress_text(detail_data) if mt == "tv" else ""
    row["update_weekdays"] = update_weekdays
    row["episode_weekdays"] = episode_weekdays
    return row


def show_search_results(bot: TelegramBotHandler, db: Session, chat_id: int, *, keyword: str, results: list[dict[str, Any]], page: int = 1, replace_task_id: int | None = None, message_id: int | None = None) -> None:
    current = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    current_ctx = dict(current.context or {})
    selected_tmdb = dict(current_ctx.get("selected_tmdb") or {})
    payload = {"items": results, "selected_tmdb": selected_tmdb, "message": current_ctx.get("search_message")}
    mid = bot._edit_or_send(
        chat_id,
        search_results_message(keyword, payload, page=page, page_size=6, replace_mode=bool(replace_task_id)),
        message_id=message_id,
        reply_markup=search_results_keyboard(len(results), page=page, page_size=6, replace_mode=bool(replace_task_id)),
    )
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="search_results",
        step="idle",
        context={
            "keyword": keyword,
            "results": results,
            "search_message": payload["message"],
            "replace_task_id": replace_task_id or 0,
            "page": page,
            "selected_tmdb": selected_tmdb,
            "task_type": str(current_ctx.get("task_type") or ""),
        },
        last_message_id=mid,
    )
    db.commit()


def run_search_resources(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    *,
    input_keyword: str,
    resource_keyword: str,
    replace_task_id: int | None,
    message_id: int | None,
    selected_tmdb: dict[str, Any] | None = None,
) -> None:
    loading_mid = bot._edit_or_send(
        chat_id,
        search_loading_message(resource_keyword, replace_mode=bool(replace_task_id)),
        message_id=message_id,
        reply_markup=keyboard([[button("✖️ 取消", "cancel"), button("🏠 首页", "home")]]),
    )
    ctx = dict(load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id).context or {})
    ctx["selected_tmdb"] = dict(selected_tmdb or {})
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="search",
        step="searching",
        context=ctx,
        last_message_id=loading_mid or message_id,
    )
    db.commit()
    result = bot._actions(db).search_resources(resource_keyword)
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        context={**ctx, "search_message": result.get("message") if not result.get("items") else None},
        last_message_id=loading_mid or message_id,
    )
    db.commit()
    show_search_results(
        bot,
        db,
        chat_id,
        keyword=input_keyword,
        results=list(result.get("items") or []),
        page=1,
        replace_task_id=replace_task_id,
        message_id=loading_mid or message_id,
    )


def dispatch_search_results(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = session.context or {}
    results = list(ctx.get("results") or [])
    keyword = str(ctx.get("keyword") or "")
    replace_task_id = int(ctx.get("replace_task_id") or 0) or None
    selected_tmdb = dict(ctx.get("selected_tmdb") or {})
    action = parts[0] if parts else "list"
    if action == "list":
        page = int(parts[1]) if len(parts) > 1 and str(parts[1]).isdigit() else 1
        show_search_results(bot, db, chat_id, keyword=keyword, results=results, page=page, replace_task_id=replace_task_id, message_id=message_id)
    elif action == "create":
        idx = int(parts[1])
        if idx >= len(results):
            raise ValueError("搜索结果不存在")
        item = results[idx]
        seed = {"task_type": "drama", "taskname": item.get("taskname") or "", "shareurl": item.get("shareurl") or "", "enabled": True}
        if int(selected_tmdb.get("id") or 0) > 0 and str(selected_tmdb.get("media_type") or "").strip():
            seed["tmdb_id"] = int(selected_tmdb.get("id") or 0)
            seed["tmdb_media_type"] = str(selected_tmdb.get("media_type") or "")
            seed["__tmdb_title__"] = str(selected_tmdb.get("display_title") or selected_tmdb.get("title") or selected_tmdb.get("name") or "")
            seed["taskname"] = str(selected_tmdb.get("display_title") or selected_tmdb.get("title") or selected_tmdb.get("name") or seed["taskname"])
        draft = editor.flatten_seed(TASK_FIELDS, seed)
        editor.start_editor(bot, db, chat_id, kind="task", title="基于搜索结果新建任务", fields=TASK_FIELDS, draft=draft, message_id=message_id)
    elif action == "replace":
        idx = int(parts[1])
        if idx >= len(results):
            raise ValueError("搜索结果不存在")
        if not replace_task_id:
            raise ValueError("没有指定要替换的任务")
        item = results[idx]
        task = bot._actions(db).replace_task_shareurl(
            replace_task_id,
            str(item.get("shareurl") or ""),
            tmdb_id=int(selected_tmdb.get("id") or 0) or None,
            tmdb_media_type=str(selected_tmdb.get("media_type") or "") or None,
        )
        tasks.show_task_detail(
            bot,
            db,
            chat_id,
            int(task["id"]),
            message_id=message_id,
            back_page=int(ctx.get("page") or 1),
            task_type=str(ctx.get("task_type") or "") or None,
        )


def handle_keyword(bot: TelegramBotHandler, db: Session, chat_id: int, text: str, session: TelegramSessionData) -> None:
    if shares.apply_share_text(bot, db, chat_id, text, session):
        return
    replace_task_id = int((session.context.get("replace_task_id") or 0) or 0) or None
    if int(session.context.get("tmdb_id") or 0) > 0 and str(session.context.get("tmdb_media_type") or "").strip():
        selected_tmdb = {
            "id": int(session.context.get("tmdb_id") or 0),
            "media_type": str(session.context.get("tmdb_media_type") or ""),
            "display_title": str(session.context.get("tmdb_title") or text),
            "standard_keyword": str(session.context.get("tmdb_title") or text),
        }
        run_search_resources(
            bot,
            db,
            chat_id,
            input_keyword=text,
            resource_keyword=str(selected_tmdb.get("standard_keyword") or text),
            replace_task_id=replace_task_id,
            message_id=session.last_message_id,
            selected_tmdb=selected_tmdb,
        )
        return
    loading_mid = bot._edit_or_send(
        chat_id,
        tmdb_loading_message(text, replace_mode=bool(replace_task_id)),
        message_id=session.last_message_id,
        reply_markup=keyboard([[button("✖️ 取消", "cancel"), button("🏠 首页", "home")]]),
    )
    result = bot._actions(db).search_tmdb_media(text)
    if bool(result.get("configured")) and list(result.get("items") or []):
        show_tmdb_results(
            bot,
            db,
            chat_id,
            keyword=text,
            items=list(result.get("items") or []),
            page=1,
            replace_task_id=replace_task_id,
            message_id=loading_mid or session.last_message_id,
        )
    else:
        run_search_resources(
            bot,
            db,
            chat_id,
            input_keyword=text,
            resource_keyword=text,
            replace_task_id=replace_task_id,
            message_id=loading_mid or session.last_message_id,
        )


def show_task_tmdb_prompt(bot: TelegramBotHandler, db: Session, chat_id: int, *, message_id: int | None = None) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    draft = dict(ctx.get("draft") or {})
    lines = [
        "请输入 TMDB 关键词。",
        f"当前绑定: {editor.tmdb_binding_label(draft)}",
        "会先搜索 TMDB，选择条目后自动回填到任务草稿。",
    ]
    rows = [[button("✏️ 返回编辑器", "tm", "back"), button("🏠 首页", "home")]]
    if int(_get_nested(draft, "tmdb_id") or 0) > 0 and str(_get_nested(draft, "tmdb_media_type") or "").strip():
        rows.insert(0, [button("🧹 清空绑定", "tm", "clear")])
    mid = bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id or session.last_message_id, reply_markup=keyboard(rows))
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="task_tmdb_input",
        step="await_task_tmdb_keyword",
        context=ctx,
        last_message_id=mid,
    )
    db.commit()


def handle_binding_keyword(bot: TelegramBotHandler, db: Session, chat_id: int, text: str, session: TelegramSessionData) -> None:
    bot._edit_or_send(
        chat_id,
        tmdb_loading_message(text, replace_mode=False),
        message_id=session.last_message_id,
        reply_markup=keyboard([[button("✖️ 取消", "cancel"), button("🏠 首页", "home")]]),
    )
    result = bot._actions(db).search_tmdb_media(text)
    show_tmdb_results(
        bot,
        db,
        chat_id,
        keyword=text,
        items=list(result.get("items") or []),
        page=1,
        message_id=session.last_message_id,
        message=str(result.get("message") or "").strip() or None,
        bind_mode=True,
    )


def show_tmdb_results(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    *,
    keyword: str,
    items: list[dict[str, Any]],
    page: int = 1,
    replace_task_id: int | None = None,
    message_id: int | None = None,
    message: str | None = None,
    bind_mode: bool = False,
) -> None:
    current = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    current_ctx = dict(current.context or {})
    payload = {"items": items, "message": message}
    mid = bot._edit_or_send(
        chat_id,
        tmdb_results_message(keyword, payload, page=page, page_size=5, replace_mode=bool(replace_task_id), bind_mode=bind_mode),
        message_id=message_id,
        reply_markup=tmdb_results_keyboard(
            len(items),
            page=page,
            page_size=5,
            bind_mode=bind_mode,
            has_binding=bool(int(current_ctx.get("tmdb_id") or 0) > 0 and str(current_ctx.get("tmdb_media_type") or "").strip()),
        ),
    )
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="tmdb_results",
        step="idle",
        context={
            **current_ctx,
            "keyword": keyword,
            "tmdb_results": items,
            "replace_task_id": replace_task_id or 0,
            "page": int(current_ctx.get("page") or 1),
            "task_type": str(current_ctx.get("task_type") or ""),
            "tmdb_bind_mode": bool(bind_mode),
        },
        last_message_id=mid,
    )
    db.commit()


def _finish_binding(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    message_id: int,
    ctx: dict[str, Any],
    item: dict[str, Any] | None = None,
) -> None:
    if item is not None:
        draft = dict(ctx.get("draft") or {})
        draft["tmdb_id"] = int(item.get("id") or 0) or None
        draft["tmdb_media_type"] = str(item.get("media_type") or "")
        draft["__tmdb_title__"] = str(item.get("display_title") or item.get("title") or item.get("name") or "").strip()
        ctx["draft"] = draft
    ctx.pop("tmdb_results", None)
    ctx.pop("keyword", None)
    ctx.pop("tmdb_bind_mode", None)
    editor.return_to_editor(bot, db, chat_id, message_id, kind="task", ctx=ctx)


def dispatch_tmdb_results(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    items = list(ctx.get("tmdb_results") or [])
    keyword = str(ctx.get("keyword") or "")
    replace_task_id = int(ctx.get("replace_task_id") or 0) or None
    action = parts[0] if parts else "list"
    bind_mode = bool(ctx.get("tmdb_bind_mode"))
    if action == "list":
        page = int(parts[1]) if len(parts) > 1 and str(parts[1]).isdigit() else 1
        show_tmdb_results(bot, db, chat_id, keyword=keyword, items=items, page=page, replace_task_id=replace_task_id, message_id=message_id, bind_mode=bind_mode)
        return
    if action == "pick":
        idx = int(parts[1]) if len(parts) > 1 else -1
        if idx < 0 or idx >= len(items):
            raise ValueError("TMDB 条目不存在")
        item = dict(items[idx] or {})
        if bind_mode:
            _finish_binding(bot, db, chat_id, message_id, ctx, item)
            return
        resource_keyword = str(item.get("standard_keyword") or item.get("display_title") or keyword).strip() or keyword
        run_search_resources(
            bot,
            db,
            chat_id,
            input_keyword=keyword,
            resource_keyword=resource_keyword,
            replace_task_id=replace_task_id,
            message_id=message_id,
            selected_tmdb=item,
        )
        return
    if action == "input" and bind_mode:
        show_task_tmdb_prompt(bot, db, chat_id, message_id=message_id)
        return
    if action in {"back", "clear"} and bind_mode:
        _finish_binding(bot, db, chat_id, message_id, ctx, {} if action == "clear" else None)
        return
    if action == "skip":
        run_search_resources(
            bot,
            db,
            chat_id,
            input_keyword=keyword,
            resource_keyword=keyword,
            replace_task_id=replace_task_id,
            message_id=message_id,
            selected_tmdb=None,
        )
        return
    show_tmdb_results(bot, db, chat_id, keyword=keyword, items=items, page=1, replace_task_id=replace_task_id, message_id=message_id)
