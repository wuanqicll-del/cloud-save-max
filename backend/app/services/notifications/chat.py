from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import urllib.parse

import requests

from .channels import result_for


def dingding_bot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("DD_BOT_SECRET") or not push_config.get("DD_BOT_TOKEN"):
        return result_for("dingding", False, "not_configured")

    timestamp = str(round(time.time() * 1000))
    secret_enc = push_config.get("DD_BOT_SECRET").encode("utf-8")
    string_to_sign = "{}\n{}".format(timestamp, push_config.get("DD_BOT_SECRET"))
    string_to_sign_enc = string_to_sign.encode("utf-8")
    hmac_code = hmac.new(secret_enc, string_to_sign_enc, digestmod=hashlib.sha256).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
    url = f"https://oapi.dingtalk.com/robot/send?access_token={push_config.get('DD_BOT_TOKEN')}&timestamp={timestamp}&sign={sign}"
    headers = {"Content-Type": "application/json;charset=utf-8"}
    data = {"msgtype": "text", "text": {"content": f"{title}\n\n{content}"}}
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("dingding", False, str(exc))
    ok = response.get("errcode") == 0
    return result_for("dingding", ok, None if ok else json.dumps(response, ensure_ascii=False))


def feishu_bot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("FSKEY"):
        return result_for("feishu", False, "not_configured")

    url = f"https://open.feishu.cn/open-apis/bot/v2/hook/{push_config.get('FSKEY')}"
    headers = {"Content-Type": "application/json"}
    data = {"msg_type": "text", "content": {"text": f"{title}\n\n{content}"}}
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("feishu", False, str(exc))
    ok = response.get("StatusCode") == 0 or response.get("code") == 0
    return result_for("feishu", ok, None if ok else json.dumps(response, ensure_ascii=False))


def go_cqhttp(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("GOBOT_URL") or not push_config.get("GOBOT_QQ"):
        return result_for("gocqhttp", False, "not_configured")

    url = push_config.get("GOBOT_URL")
    data = {"message": f"{title}\n\n{content}"}
    headers = {"Content-Type": "application/json"}
    if push_config.get("GOBOT_TOKEN"):
        headers["Authorization"] = f"Bearer {push_config.get('GOBOT_TOKEN')}"

    if "/send_private_msg" in url:
        data["user_id"] = push_config.get("GOBOT_QQ")
    elif "/send_group_msg" in url:
        data["group_id"] = push_config.get("GOBOT_QQ")
    else:
        return result_for("gocqhttp", False, "invalid_url")

    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("gocqhttp", False, str(exc))
    ok = response.get("status") == "ok"
    return result_for("gocqhttp", ok, None if ok else json.dumps(response, ensure_ascii=False))


def chat(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("CHAT_URL") or not push_config.get("CHAT_TOKEN"):
        return result_for("synology_chat", False, "not_configured")

    url = push_config.get("CHAT_URL")
    headers = {"Content-Type": "application/json"}
    data = {"token": push_config.get("CHAT_TOKEN"), "text": f"{title}\n{content}"}
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("synology_chat", False, str(exc))
    ok = bool(response.get("success"))
    return result_for("synology_chat", ok, None if ok else json.dumps(response, ensure_ascii=False))


def qmsg_bot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("QMSG_KEY") or not push_config.get("QMSG_TYPE"):
        return result_for("qmsg", False, "not_configured")

    url = f"https://qmsg.zendee.cn/{push_config.get('QMSG_TYPE')}/{push_config.get('QMSG_KEY')}"
    data = {"msg": f"{title}\n\n{content}"}
    try:
        response = requests.post(url=url, data=data, timeout=15).json()
    except Exception as exc:
        return result_for("qmsg", False, str(exc))
    ok = response.get("code") == 0
    return result_for("qmsg", ok, None if ok else json.dumps(response, ensure_ascii=False))


def wecom_app(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("QYWX_AM"):
        return result_for("wecom_app", False, "not_configured")

    origin = push_config.get("QYWX_ORIGIN") or "https://qyapi.weixin.qq.com"
    parts = [(item or "").strip() for item in str(push_config.get("QYWX_AM") or "").split(",")]
    if len(parts) != 4 or not all(parts):
        return result_for("wecom_app", False, "invalid_QYWX_AM")
    corpid, corpsecret, agentid, touser = parts
    token_url = f"{origin}/cgi-bin/gettoken?corpid={corpid}&corpsecret={corpsecret}"
    try:
        token_resp = requests.get(token_url, timeout=15).json()
    except Exception as exc:
        return result_for("wecom_app", False, str(exc))
    access_token = token_resp.get("access_token")
    if not access_token:
        return result_for("wecom_app", False, json.dumps(token_resp, ensure_ascii=False))

    send_url = f"{origin}/cgi-bin/message/send?access_token={access_token}"
    data = {
        "touser": touser,
        "msgtype": "text",
        "agentid": agentid,
        "text": {"content": f"{title}\n\n{content}"},
        "safe": 0,
    }
    response = requests.post(send_url, data=json.dumps(data), timeout=15).json()
    ok = response.get("errcode") == 0
    return result_for("wecom_app", ok, None if ok else json.dumps(response, ensure_ascii=False))


def wecom_bot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("QYWX_KEY"):
        return result_for("wecom_bot", False, "not_configured")

    url = push_config.get("QYWX_KEY")
    headers = {"Content-Type": "application/json"}
    data = {"msgtype": "text", "text": {"content": f"{title}\n\n{content}"}}
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("wecom_bot", False, str(exc))
    ok = response.get("errcode") == 0
    return result_for("wecom_bot", ok, None if ok else json.dumps(response, ensure_ascii=False))


def telegram_bot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("TG_BOT_TOKEN") or not push_config.get("TG_USER_ID"):
        return result_for("telegram", False, "not_configured")

    tg_api_host = push_config.get("TG_API_HOST") or "https://api.telegram.org"
    token = push_config.get("TG_BOT_TOKEN")
    chat_id = push_config.get("TG_USER_ID")
    proxy_host = push_config.get("TG_PROXY_HOST")
    proxy_port = push_config.get("TG_PROXY_PORT")
    proxy_auth = push_config.get("TG_PROXY_AUTH")

    if proxy_host and proxy_port:
        proxy_url = f"http://{proxy_host}:{proxy_port}"
        if proxy_auth:
            proxy_url = f"http://{proxy_auth}@{proxy_host}:{proxy_port}"
        proxies = {"http": proxy_url, "https": proxy_url}
    else:
        proxies = None

    url = f"{tg_api_host}/bot{token}/sendMessage"
    data = {"chat_id": chat_id, "text": f"{title}\n\n{content}"}
    try:
        response = requests.post(url=url, data=data, proxies=proxies, timeout=15).json()
    except Exception as exc:
        return result_for("telegram", False, str(exc))
    ok = bool(response.get("ok"))
    return result_for("telegram", ok, None if ok else json.dumps(response, ensure_ascii=False))


def aibotk(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("AIBOTK_KEY") or not push_config.get("AIBOTK_TYPE") or not push_config.get("AIBOTK_NAME"):
        return result_for("aibotk", False, "not_configured")

    url = "http://wechat.aibotk.com/openapi/v1/sendMsg"
    headers = {"Content-Type": "application/json"}
    data = {
        "apiKey": push_config.get("AIBOTK_KEY"),
        "type": push_config.get("AIBOTK_TYPE"),
        "name": push_config.get("AIBOTK_NAME"),
        "msg": f"{title}\n\n{content}",
    }
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("aibotk", False, str(exc))
    ok = response.get("code") == 0
    return result_for("aibotk", ok, None if ok else json.dumps(response, ensure_ascii=False))


def chronocat(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("CHRONOCAT_URL") or not push_config.get("CHRONOCAT_QQ") or not push_config.get("CHRONOCAT_TOKEN"):
        return result_for("chronocat", False, "not_configured")

    url = push_config.get("CHRONOCAT_URL")
    headers = {"Content-Type": "application/json"}
    data = {
        "token": push_config.get("CHRONOCAT_TOKEN"),
        "qq": push_config.get("CHRONOCAT_QQ"),
        "text": f"{title}\n\n{content}",
    }
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("chronocat", False, str(exc))
    ok = response.get("code") == 0
    return result_for("chronocat", ok, None if ok else json.dumps(response, ensure_ascii=False))


def dodo_bot(title: str, content: str, push_config: dict) -> dict[str, object]:
    if (
        not push_config.get("DODO_BOTTOKEN")
        or not push_config.get("DODO_BOTID")
        or not push_config.get("DODO_LANDSOURCEID")
        or not push_config.get("DODO_SOURCEID")
    ):
        return result_for("dodo", False, "not_configured")

    url = "https://botopen.imdodo.com/api/v2/chat/sendMessage"
    headers = {"Content-Type": "application/json;charset=utf-8"}
    data = {
        "botId": push_config.get("DODO_BOTID"),
        "dodoSourceId": push_config.get("DODO_SOURCEID"),
        "landSourceId": push_config.get("DODO_LANDSOURCEID"),
        "messageType": 1,
        "messageBody": {"content": f"{title}\n\n{content}"},
    }
    try:
        response = requests.post(url=url, data=json.dumps(data), headers=headers, timeout=15).json()
    except Exception as exc:
        return result_for("dodo", False, str(exc))
    ok = response.get("status") == 0
    return result_for("dodo", ok, None if ok else json.dumps(response, ensure_ascii=False))
