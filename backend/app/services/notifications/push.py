from __future__ import annotations

import json
from email.header import Header

import requests

from .channels import result_for


def bark(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("BARK_PUSH"):
        return result_for("bark", False, "not_configured")

    if push_config.get("BARK_PUSH").startswith("http"):
        url = f"{push_config.get('BARK_PUSH')}"
    else:
        url = f"https://api.day.app/{push_config.get('BARK_PUSH')}"

    bark_params = {
        "BARK_ARCHIVE": "isArchive",
        "BARK_GROUP": "group",
        "BARK_SOUND": "sound",
        "BARK_ICON": "icon",
        "BARK_LEVEL": "level",
        "BARK_URL": "url",
    }
    data = {
        "title": title,
        "body": content,
    }
    for pair in filter(
        lambda pairs: pairs[0].startswith("BARK_")
        and pairs[0] != "BARK_PUSH"
        and pairs[1]
        and bark_params.get(pairs[0]),
        push_config.items(),
    ):
        data[bark_params.get(pair[0])] = pair[1]
    headers = {"Content-Type": "application/json;charset=utf-8"}
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("bark", False, str(exc))
    ok = response.get("code") == 200
    return result_for("bark", ok, None if ok else json.dumps(response, ensure_ascii=False))


def gotify(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("GOTIFY_URL") or not push_config.get("GOTIFY_TOKEN"):
        return result_for("gotify", False, "not_configured")

    url = f"{push_config.get('GOTIFY_URL')}/message?token={push_config.get('GOTIFY_TOKEN')}"
    headers = {"Content-Type": "application/json"}
    data = {"title": title, "message": content, "priority": push_config.get("GOTIFY_PRIORITY")}
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("gotify", False, str(exc))
    ok = bool(response.get("id"))
    return result_for("gotify", ok, None if ok else json.dumps(response, ensure_ascii=False))


def iGot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("IGOT_PUSH_KEY"):
        return result_for("igot", False, "not_configured")

    url = "https://push.hellyw.com/" + push_config.get("IGOT_PUSH_KEY")
    headers = {"Content-Type": "application/json"}
    data = {"title": title, "content": content}
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("igot", False, str(exc))
    ok = response.get("ret") == 0
    return result_for("igot", ok, None if ok else json.dumps(response, ensure_ascii=False))


def serverJ(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("PUSH_KEY"):
        return result_for("serverj", False, "not_configured")

    url = "https://sctapi.ftqq.com/" + push_config.get("PUSH_KEY") + ".send"
    data = {"title": title, "desp": content}
    try:
        response = requests.post(url=url, data=data, timeout=15).json()
    except Exception as exc:
        return result_for("serverj", False, str(exc))
    ok = response.get("code") == 0
    return result_for("serverj", ok, None if ok else json.dumps(response, ensure_ascii=False))


def pushdeer(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("DEER_KEY"):
        return result_for("pushdeer", False, "not_configured")

    url = push_config.get("DEER_URL") or "https://api2.pushdeer.com/message/push"
    data = {"pushkey": push_config.get("DEER_KEY"), "text": title, "desp": content, "type": "markdown"}
    try:
        response = requests.post(url=url, data=data, timeout=15).json()
    except Exception as exc:
        return result_for("pushdeer", False, str(exc))
    ok = response.get("code") == 0
    return result_for("pushdeer", ok, None if ok else json.dumps(response, ensure_ascii=False))


def pushplus_bot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("PUSH_PLUS_TOKEN"):
        return result_for("pushplus", False, "not_configured")

    url = "http://www.pushplus.plus/send"
    data = {
        "token": push_config.get("PUSH_PLUS_TOKEN"),
        "title": title,
        "content": content,
        "template": push_config.get("PUSH_PLUS_TEMPLATE"),
        "channel": push_config.get("PUSH_PLUS_CHANNEL"),
        "webhook": push_config.get("PUSH_PLUS_WEBHOOK"),
        "callbackUrl": push_config.get("PUSH_PLUS_CALLBACKURL"),
        "to": push_config.get("PUSH_PLUS_TO"),
    }
    if push_config.get("PUSH_PLUS_USER"):
        data["topic"] = push_config.get("PUSH_PLUS_USER")
    try:
        response = requests.post(url=url, data=json.dumps(data), headers={"Content-Type": "application/json"}, timeout=15).json()
    except Exception as exc:
        return result_for("pushplus", False, str(exc))
    ok = response.get("code") == 200
    return result_for("pushplus", ok, None if ok else json.dumps(response, ensure_ascii=False))


def weplus_bot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("WE_PLUS_BOT_TOKEN"):
        return result_for("weplus", False, "not_configured")

    url = "https://www.wechatplus.com.cn/api/message/send"
    data = {
        "token": push_config.get("WE_PLUS_BOT_TOKEN"),
        "receiver": push_config.get("WE_PLUS_BOT_RECEIVER"),
        "msg": f"{title}\n\n{content}",
    }
    try:
        response = requests.post(url=url, data=data, timeout=15).json()
    except Exception as exc:
        return result_for("weplus", False, str(exc))
    ok = response.get("code") == 0
    return result_for("weplus", ok, None if ok else json.dumps(response, ensure_ascii=False))


def pushme(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("PUSHME_KEY"):
        return result_for("pushme", False, "not_configured")

    url = push_config.get("PUSHME_URL") or "https://push.i-i.me"
    data = {
        "push_key": push_config.get("PUSHME_KEY"),
        "title": title,
        "content": content,
        "date": push_config.get("date"),
        "type": push_config.get("type"),
    }
    try:
        response = requests.get(url=url, params=data, timeout=15).json()
    except Exception as exc:
        return result_for("pushme", False, str(exc))
    ok = response.get("code") == 0
    return result_for("pushme", ok, None if ok else json.dumps(response, ensure_ascii=False))


def ntfy(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("NTFY_TOPIC"):
        return result_for("ntfy", False, "not_configured")

    base_url = push_config.get("NTFY_URL") or "https://ntfy.sh"
    topic = push_config.get("NTFY_TOPIC")
    url = f"{base_url}/{topic}"
    headers = {
        "Title": Header(title, "utf-8").encode(),
        "Priority": str(push_config.get("NTFY_PRIORITY") or "3"),
    }
    if push_config.get("NTFY_TOKEN"):
        headers["Authorization"] = f"Bearer {push_config.get('NTFY_TOKEN')}"
    if push_config.get("NTFY_USERNAME") and push_config.get("NTFY_PASSWORD"):
        auth = (push_config.get("NTFY_USERNAME"), push_config.get("NTFY_PASSWORD"))
    else:
        auth = None
    if push_config.get("NTFY_ACTIONS"):
        headers["Actions"] = push_config.get("NTFY_ACTIONS")

    try:
        response = requests.post(url=url, data=content.encode("utf-8"), headers=headers, auth=auth, timeout=15)
    except Exception as exc:
        return result_for("ntfy", False, str(exc))
    ok = response.status_code == 200
    return result_for("ntfy", ok, None if ok else f"{response.status_code} {response.text}")


def wxpusher_bot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("WXPUSHER_APP_TOKEN"):
        return result_for("wxpusher", False, "not_configured")

    url = "https://wxpusher.zjiecode.com/api/send/message"
    payload = {
        "appToken": push_config.get("WXPUSHER_APP_TOKEN"),
        "content": f"{title}\n\n{content}",
        "contentType": 1,
    }
    topic_ids = str(push_config.get("WXPUSHER_TOPIC_IDS") or "").strip()
    uids = str(push_config.get("WXPUSHER_UIDS") or "").strip()
    if topic_ids:
        payload["topicIds"] = [int(x) for x in topic_ids.split(";") if str(x).strip().isdigit()]
    if uids:
        payload["uids"] = [x for x in uids.split(";") if str(x).strip()]

    try:
        response = requests.post(url=url, json=payload, timeout=15).json()
    except Exception as exc:
        return result_for("wxpusher", False, str(exc))
    ok = response.get("code") == 1000
    return result_for("wxpusher", ok, None if ok else json.dumps(response, ensure_ascii=False))
