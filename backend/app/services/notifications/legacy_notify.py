from __future__ import annotations

import os
import re
import threading

import requests

from .push import bark, gotify, iGot, serverJ, pushdeer, pushplus_bot, weplus_bot, pushme, ntfy, wxpusher_bot
from .chat import (
    dingding_bot,
    feishu_bot,
    go_cqhttp,
    chat,
    qmsg_bot,
    wecom_app,
    wecom_bot,
    telegram_bot,
    aibotk,
    chronocat,
    dodo_bot,
)
from .integrations import smtp, custom_notify
from .channels import DEFAULT_PUSH_CONFIG, channel_id_for, enabled_channels, result_for


_send_lock = threading.Lock()


_defaults = {key: os.getenv(key) or value for key, value in DEFAULT_PUSH_CONFIG.items()}


def one() -> str:
    url = "https://v1.hitokoto.cn/"
    res = requests.get(url, timeout=15).json()
    return res["hitokoto"] + "    ----" + res["from"]


def _configured_channels(push_config):
    notify_function = []
    if push_config.get("BARK_PUSH"):
        notify_function.append(bark)
    if push_config.get("DD_BOT_TOKEN") and push_config.get("DD_BOT_SECRET"):
        notify_function.append(dingding_bot)
    if push_config.get("FSKEY"):
        notify_function.append(feishu_bot)
    if push_config.get("GOBOT_URL") and push_config.get("GOBOT_QQ"):
        notify_function.append(go_cqhttp)
    if push_config.get("GOTIFY_URL") and push_config.get("GOTIFY_TOKEN"):
        notify_function.append(gotify)
    if push_config.get("IGOT_PUSH_KEY"):
        notify_function.append(iGot)
    if push_config.get("PUSH_KEY"):
        notify_function.append(serverJ)
    if push_config.get("DEER_KEY"):
        notify_function.append(pushdeer)
    if push_config.get("CHAT_URL") and push_config.get("CHAT_TOKEN"):
        notify_function.append(chat)
    if push_config.get("PUSH_PLUS_TOKEN"):
        notify_function.append(pushplus_bot)
    if push_config.get("WE_PLUS_BOT_TOKEN"):
        notify_function.append(weplus_bot)
    if push_config.get("QMSG_KEY") and push_config.get("QMSG_TYPE"):
        notify_function.append(qmsg_bot)
    if push_config.get("QYWX_AM"):
        notify_function.append(wecom_app)
    if push_config.get("QYWX_KEY"):
        notify_function.append(wecom_bot)
    if push_config.get("TG_BOT_TOKEN") and push_config.get("TG_USER_ID"):
        notify_function.append(telegram_bot)
    if push_config.get("AIBOTK_KEY") and push_config.get("AIBOTK_TYPE") and push_config.get("AIBOTK_NAME"):
        notify_function.append(aibotk)
    if (
        push_config.get("SMTP_SERVER")
        and push_config.get("SMTP_SSL")
        and push_config.get("SMTP_EMAIL")
        and push_config.get("SMTP_PASSWORD")
        and push_config.get("SMTP_NAME")
    ):
        notify_function.append(smtp)
    if push_config.get("PUSHME_KEY"):
        notify_function.append(pushme)
    if push_config.get("CHRONOCAT_URL") and push_config.get("CHRONOCAT_QQ") and push_config.get("CHRONOCAT_TOKEN"):
        notify_function.append(chronocat)
    if (
        push_config.get("DODO_BOTTOKEN")
        and push_config.get("DODO_BOTID")
        and push_config.get("DODO_LANDSOURCEID")
        and push_config.get("DODO_SOURCEID")
    ):
        notify_function.append(dodo_bot)
    if push_config.get("WEBHOOK_URL") and push_config.get("WEBHOOK_METHOD"):
        notify_function.append(custom_notify)
    if push_config.get("NTFY_TOPIC"):
        notify_function.append(ntfy)
    if push_config.get("WXPUSHER_APP_TOKEN") and (push_config.get("WXPUSHER_TOPIC_IDS") or push_config.get("WXPUSHER_UIDS")):
        notify_function.append(wxpusher_bot)
    return notify_function


def send(title: str, content: str, ignore_default_config: bool = False, channels: list[str] | None = None, **kwargs) -> list[dict[str, object]]:
    with _send_lock:
        push_config = dict(kwargs) if kwargs and ignore_default_config else {**_defaults, **kwargs}
        if not content:
            return []

        skipTitle = os.getenv("SKIP_PUSH_TITLE")
        if skipTitle:
            if title in re.split("\n", skipTitle):
                return []

        hitokoto = push_config.get("HITOKOTO")
        if hitokoto and str(hitokoto).lower() != "false":
            content += "\n\n" + one()

        enabled_map = enabled_channels(push_config)
        filter_set = set(channels or [])
        funcs = []
        for mode in _configured_channels(push_config):
            channel_id = channel_id_for(mode.__name__)
            if filter_set and channel_id not in filter_set:
                continue
            if channel_id in enabled_map and not enabled_map[channel_id]:
                continue
            funcs.append((channel_id, mode))

        results: list[dict[str, object]] = []
        mutex = threading.Lock()

        def _runner(channel_id: str, func):
            try:
                res = func(title, content, push_config)
                if isinstance(res, dict):
                    if "channel" not in res:
                        res["channel"] = channel_id
                    with mutex:
                        results.append(res)
                else:
                    with mutex:
                        results.append(result_for(channel_id, True, None))
            except Exception as exc:
                with mutex:
                    results.append(result_for(channel_id, False, str(exc)))

        ts = [threading.Thread(target=_runner, args=(channel_id, mode), name=mode.__name__) for channel_id, mode in funcs]
        [t.start() for t in ts]
        [t.join() for t in ts]
        return results
