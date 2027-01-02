from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any, TYPE_CHECKING
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.orm import Session

from app.extensions.adapters.adapter_factory import AdapterFactory
from app.schemas.task_browse import SharePreviewIn
from app.services.telegram_bot import editor
from app.services.telegram_bot.editor import TASK_FIELDS
from app.services.telegram_bot.formatters import button, keyboard, nested_value as _get_nested
from app.services.telegram_bot.session_store import TelegramSessionData, load_session_data, save_session_data

if TYPE_CHECKING:
    from app.services.telegram_bot.handlers import TelegramBotHandler


def all_http_urls(text: str) -> list[str]:
    normalized = str(text or "").strip().replace("？", "?").replace("＆", "&")
    urls = [str(x or "").strip() for x in re.findall(r"https?://[^\s]+", normalized)]
    return list(dict.fromkeys(x for x in urls if x))


def _rewrite_shareurl_with_fid(shareurl: str, fid: str | None) -> str:
    raw = str(shareurl or "").strip()
    target_fid = str(fid or "").strip()
    if not raw:
        return raw
    if "yun.139.com" in raw or "caiyun.139.com" in raw:
        parsed = urlsplit(raw)
        if parsed.fragment:
            frag_path, frag_query = (parsed.fragment.split("?", 1) + [""])[:2]
            frag_pairs = [(k, v) for k, v in parse_qsl(frag_query, keep_blank_values=True) if str(k).lower() != "fid"]
            if target_fid and target_fid not in ("0", "root"):
                frag_pairs.append(("fid", target_fid))
            rebuilt_fragment = frag_path if not frag_pairs else f"{frag_path}?{urlencode(frag_pairs)}"
            return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, rebuilt_fragment)).strip()
        query_pairs = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if str(k).lower() != "fid"]
        if target_fid and target_fid not in ("0", "root"):
            query_pairs.append(("fid", target_fid))
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query_pairs), parsed.fragment)).strip()
    if not target_fid or target_fid == "0":
        match = re.search(r".*s/[a-zA-Z0-9\-_]+(\?[^#]*)?", raw)
        return str(match.group(0) if match else raw.split("#")[0]).strip()
    if target_fid in raw:
        match = re.search(rf".*/{re.escape(target_fid)}[^/]*", raw)
        if match:
            return str(match.group(0) or "").strip() or raw
    return f"{raw.split('#')[0]}#/list/share/{target_fid}"


def _to_sort_ts(value: Any) -> float:
    try:
        number = float(value)
        return number if number > 1e12 else number * 1000
    except Exception:
        pass
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.timestamp() * 1000
    except Exception:
        return 0.0


def _format_display_datetime(value: Any) -> str:
    if value in (None, ""):
        return "-"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    raw = str(value).strip()
    if not raw:
        return "-"
    match = re.search(r"(-?\d{10,19})", raw)
    if match:
        try:
            number = float(match.group(1))
            while number > 1e12:
                number /= 1000.0
            if number > 0:
                return datetime.fromtimestamp(number).strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
    try:
        number = float(raw)
        while number > 1e12:
            number /= 1000.0
        if number > 0:
            return datetime.fromtimestamp(number).strftime("%Y-%m-%d %H:%M")
    except Exception:
        pass
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return raw


def parse_candidate(raw_text: str, drive_type: str) -> tuple[str | None, str, Any]:
    adapter = AdapterFactory.create_adapter(str(drive_type), no_login=True, account_name="tg_share_text")
    pwd_id: str | None = None
    passcode = ""
    extracted_pdir_fid: Any = None
    if adapter is not None:
        try:
            pwd_id, passcode, extracted_pdir_fid, _ = adapter.extract_url(raw_text)
        except Exception:
            pwd_id = None
            passcode = ""
            extracted_pdir_fid = None
    return pwd_id, passcode, extracted_pdir_fid


def format_task_preview(payload: SharePreviewIn, data: dict[str, Any]) -> dict[str, Any]:
    resolved_fid = str(data.get("pdir_fid") or "").strip()
    data["shareurl"] = payload.shareurl
    data["resolved_shareurl"] = _rewrite_shareurl_with_fid(payload.shareurl, resolved_fid or payload.pdir_fid)
    items = list(data.get("items") or [])
    reasons = {'filtered_by_keyword': '匹配过滤词',
               'filtered_by_size': '大小小于阈值', 'filtered_by_file_filter': '不包含筛选词',
               'filtered_by_file_date': '早于文件时间过滤', 'filtered_by_filename_date': '文件名日期早于设定日期',
               'filtered_by_search': '不匹配筛选规则'}
    for item in items:
        if not isinstance(item, dict):
            continue
        item['filter_reason'] = item.get('filtered_by_folder') or item.get('skip_reason') or next(
            (text for key, text in reasons.items() if item.get(key)), None)
        item["updated_at_display"] = _format_display_datetime(item.get("updated_at"))
    items.sort(key=lambda x: (not bool(x.get("is_dir")), -_to_sort_ts(x.get("updated_at")), str(x.get("name") or "").lower()))
    data["items"] = items
    return data


def _suggest_taskname_from_share_text(text: str, shareurl: str, latest_video_name: str | None = None) -> str:
    candidate = str(text or "").strip()
    if shareurl:
        candidate = candidate.replace(str(shareurl).strip(), " ")
    candidate = re.sub(r"https?://[^\s]+", " ", candidate)
    candidate = re.sub(r"(提取码|访问码|密码|pwd|password)[：:\s#-]*[A-Za-z0-9]{4,8}", " ", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"[（(][A-Za-z0-9]{4}[)）]", " ", candidate)
    candidate = re.sub(r"\s+", " ", candidate).strip(" -_|,，:：")
    if len(candidate) >= 2:
        return candidate[:120]
    latest_name = str(latest_video_name or "").strip()
    if latest_name:
        fallback, _ext = os.path.splitext(latest_name)
        return (fallback or latest_name)[:120]
    return ""


def _preferred_task_id_from_session(scene: str, context: dict[str, Any]) -> int | None:
    if scene in {"task_detail", "task_editor"}:
        return int(context.get("task_id") or context.get("target_id") or 0) or None
    if scene in {"search", "search_results", "tmdb_results"}:
        return int(context.get("replace_task_id") or 0) or None
    return None


def short_link_text(value: str, limit: int = 56) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def apply_task_share_autofill(
    bot: TelegramBotHandler,
    db: Session,
    draft: dict[str, Any],
    *,
    raw_text: str | None = None,
    selected_shareurl: str | None = None,
) -> tuple[dict[str, Any], str | None]:
    shareurl = str(_get_nested(draft, "shareurl") or "").strip()
    if not shareurl:
        return draft, None
    parsed_text = str(raw_text or shareurl).strip() or shareurl
    picked_shareurl = str(selected_shareurl or shareurl).strip() or shareurl
    info = bot._actions(db).inspect_share_candidate(parsed_text, picked_shareurl)
    if not info or not bool(info.get("parsed")):
        return draft, str(info.get("preview_message") or "无法解析分享链接") if info else "无法解析分享链接"
    resolved_shareurl = str(info.get("resolved_shareurl") or info.get("shareurl") or shareurl).strip() or shareurl
    suggested_account_name = str(info.get("suggested_account_name") or "").strip()
    latest_video = dict(info.get("latest_video") or {})
    suggested_taskname = _suggest_taskname_from_share_text(parsed_text, resolved_shareurl, str(latest_video.get("name") or ""))
    if suggested_account_name:
        editor.set_nested(draft, "account_name", suggested_account_name)
    if suggested_taskname and not str(_get_nested(draft, "taskname") or "").strip():
        editor.set_nested(draft, "taskname", suggested_taskname)
    editor.set_nested(draft, "shareurl", resolved_shareurl)
    editor.set_nested(draft, "__share_folder_label__", editor.share_folder_label(resolved_shareurl))
    return draft, str(info.get("preview_message") or "").strip() or None


def show_share_candidate_picker(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    *,
    text: str,
    candidates: list[dict[str, Any]],
    session: TelegramSessionData,
    message_id: int | None = None,
) -> None:
    rows: list[list[dict[str, str]]] = []
    lines = [
        "🔗 检测到多条网盘链接",
        "",
        "请选择要用于创建或修改任务的链接：",
    ]
    for idx, item in enumerate(candidates):
        shareurl = str(item.get("shareurl") or "").strip()
        drive_type = str(item.get("drive_type") or "-").strip() or "-"
        lines.append(f"#{idx + 1} {drive_type} · {short_link_text(shareurl, 72)}")
        rows.append([button(f"#{idx + 1} {drive_type} · {short_link_text(shareurl, 28)}", "shr", "pick", idx)])
    rows.append([button("✖️ 取消", "cancel"), button("🏠 首页", "home")])
    mid = bot._edit_or_send(chat_id, "\n".join(lines), message_id=message_id or session.last_message_id, reply_markup=keyboard(rows))
    ctx = dict(session.context or {})
    ctx["share_text"] = text
    ctx["share_candidates"] = candidates
    save_session_data(
        db,
        chat_id=chat_id,
        user_id=bot.config.user_id,
        scene="share_picker",
        step="idle",
        context=ctx,
        last_message_id=mid,
    )
    db.commit()


def dispatch_share_picker(bot: TelegramBotHandler, db: Session, chat_id: int, message_id: int, parts: list[str]) -> None:
    session = load_session_data(db, chat_id=chat_id, user_id=bot.config.user_id)
    ctx = dict(session.context or {})
    candidates = list(ctx.get("share_candidates") or [])
    text = str(ctx.get("share_text") or "")
    action = parts[0] if parts else "list"
    if action == "pick":
        idx = int(parts[1]) if len(parts) > 1 else -1
        if idx < 0 or idx >= len(candidates):
            raise ValueError("分享链接不存在")
        shareurl = str((candidates[idx] or {}).get("shareurl") or "").strip()
        if not shareurl:
            raise ValueError("分享链接不存在")
        apply_share_text(bot, db, chat_id, text, session, selected_shareurl=shareurl)
        return
    bot._show_home(db, chat_id, message_id=message_id)


def apply_share_text(bot: TelegramBotHandler, db: Session, chat_id: int, text: str, session: TelegramSessionData, *, selected_shareurl: str | None = None) -> bool:
    shareurl_hint = str(selected_shareurl or "").strip()
    candidates = bot._actions(db).extract_share_candidates(text)
    if not candidates:
        return False
    if not shareurl_hint and len(candidates) > 1:
        show_share_candidate_picker(bot, db, chat_id, text=text, candidates=candidates, session=session)
        return True
    picked_shareurl = shareurl_hint or str(candidates[0].get("shareurl") or "")
    loading_mid = bot._edit_or_send(
        chat_id,
        "⏳ 正在解析分享链接并准备任务草稿...\n\n识别到消息中包含网盘链接，正在自动进入任务流程。",
        message_id=session.last_message_id,
        reply_markup=keyboard([[button("✖️ 取消", "cancel"), button("🏠 首页", "home")]]),
    )
    info = bot._actions(db).inspect_share_candidate(text, picked_shareurl)
    if not info or not bool(info.get("parsed")):
        bot._edit_or_send(
            chat_id,
            "未能解析这条网盘分享链接，请检查链接或提取码后重试。",
            message_id=loading_mid or session.last_message_id,
            reply_markup=keyboard([[button("🏠 首页", "home")]]),
        )
        return True
    _start_share_editor(bot, db, chat_id, text, session, picked_shareurl, info, loading_mid or session.last_message_id)
    return True


def _start_share_editor(
    bot: TelegramBotHandler,
    db: Session,
    chat_id: int,
    text: str,
    session: TelegramSessionData,
    picked_shareurl: str,
    info: dict[str, Any],
    message_id: int | None,
) -> None:
    ctx = dict(session.context or {})
    scene = str(getattr(session, "scene", "") or "")
    preferred_task_id = _preferred_task_id_from_session(scene, ctx)
    matched_task = dict(info.get("matched_task") or {})
    target_task_id = preferred_task_id or (int(matched_task.get("id") or 0) or None)
    shareurl = str(info.get("resolved_shareurl") or info.get("shareurl") or text).strip()
    if target_task_id:
        seed = bot._actions(db).get_task_detail(target_task_id)
        if shareurl and shareurl != str(seed.get("shareurl") or "").strip():
            seed["shareurl"] = shareurl
        title = f"基于分享链接修改任务 #{target_task_id}"
    else:
        seed = {"task_type": "drama", "shareurl": shareurl, "enabled": True}
        title = "基于分享链接新建任务"
    seed, preview_message = apply_task_share_autofill(bot, db, seed, raw_text=text, selected_shareurl=picked_shareurl)
    if preview_message and not bool(info.get("preview_ok")):
        title += f"\n⚠️ 预检: {preview_message}"
    task_type = ctx.get("task_type") or (seed.get("task_type") if target_task_id else "") or ""
    editor.start_editor(
        bot, db, chat_id,
        kind="task",
        title=title,
        fields=TASK_FIELDS,
        draft=editor.flatten_seed(TASK_FIELDS, seed),
        target_id=target_task_id,
        message_id=message_id,
        extras={"page": int(ctx.get("page") or 1), "task_type": str(task_type)},
    )
