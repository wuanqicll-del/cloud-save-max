from __future__ import annotations

import json
import smtplib
import urllib.parse
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr

import requests

from .channels import result_for


def smtp(title: str, content: str, push_config: dict) -> dict[str, object]:
    if (
        not push_config.get("SMTP_SERVER")
        or not push_config.get("SMTP_SSL")
        or not push_config.get("SMTP_EMAIL")
        or not push_config.get("SMTP_PASSWORD")
        or not push_config.get("SMTP_NAME")
    ):
        return result_for("smtp", False, "not_configured")

    smtp_server = push_config.get("SMTP_SERVER")
    smtp_ssl = str(push_config.get("SMTP_SSL")).lower() == "true"
    smtp_email = push_config.get("SMTP_EMAIL")
    smtp_password = push_config.get("SMTP_PASSWORD")
    smtp_name = push_config.get("SMTP_NAME")
    smtp_email_to = push_config.get("SMTP_EMAIL_TO") or smtp_email
    smtp_name_to = push_config.get("SMTP_NAME_TO") or smtp_name

    msg = MIMEText(content, "plain", "utf-8")
    msg["From"] = formataddr((Header(smtp_name, "utf-8").encode(), smtp_email))
    msg["To"] = formataddr((Header(smtp_name_to, "utf-8").encode(), smtp_email_to))
    msg["Subject"] = Header(title, "utf-8").encode()

    try:
        if smtp_ssl:
            server = smtplib.SMTP_SSL(smtp_server, timeout=15)
        else:
            server = smtplib.SMTP(smtp_server, timeout=15)
        server.login(smtp_email, smtp_password)
        server.sendmail(smtp_email, smtp_email_to.split(","), msg.as_string())
        server.quit()
        return result_for("smtp", True, None)
    except Exception as e:
        return result_for("smtp", False, str(e))


def custom_notify(title: str, content: str, push_config: dict) -> dict[str, object]:
    if not push_config.get("WEBHOOK_URL") or not push_config.get("WEBHOOK_METHOD"):
        return result_for("webhook", False, "not_configured")

    WEBHOOK_URL = push_config.get("WEBHOOK_URL")
    WEBHOOK_BODY = push_config.get("WEBHOOK_BODY") or ""
    WEBHOOK_HEADERS = push_config.get("WEBHOOK_HEADERS") or ""
    WEBHOOK_METHOD = push_config.get("WEBHOOK_METHOD")
    WEBHOOK_CONTENT_TYPE = push_config.get("WEBHOOK_CONTENT_TYPE") or "application/json"

    if ("$title" not in WEBHOOK_URL) and ("$title" not in WEBHOOK_BODY):
        return result_for("webhook", False, "missing_$title")

    headers = {"Content-Type": WEBHOOK_CONTENT_TYPE}
    if WEBHOOK_HEADERS:
        try:
            headers.update(json.loads(WEBHOOK_HEADERS))
        except Exception as exc:
            return result_for("webhook", False, f"invalid_headers_json: {exc}")

    body = WEBHOOK_BODY.replace("$title", title).replace("$content", content)
    formatted_url = WEBHOOK_URL.replace("$title", urllib.parse.quote_plus(title)).replace(
        "$content", urllib.parse.quote_plus(content)
    )
    try:
        response = requests.request(method=WEBHOOK_METHOD, url=formatted_url, headers=headers, timeout=15, data=body)
    except Exception as exc:
        return result_for("webhook", False, str(exc))
    ok = response.status_code == 200
    return result_for("webhook", ok, None if ok else f"{response.status_code} {response.text}")
