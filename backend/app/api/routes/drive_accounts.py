from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

import json

from app.core.errors import ApiError, bad_request
from app.core.deps import CurrentUser, get_current_user, require_permissions
from app.core.permissions import DRIVE_ACCOUNT_READ, DRIVE_ACCOUNT_WRITE
from app.db.session import get_db
from app.schemas.drive_account import DriveAccountCreateIn, DriveAccountOut, DriveAccountStatusIn, DriveAccountUpdateIn, DriveTypeOut
from app.schemas.drive_account_auth import DriveAccountCaptchaSubmitIn, DriveAccountSmsSubmitIn
from app.schemas.drive_account_probe_scheduler import DriveAccountProbeSchedulerSettingOut, DriveAccountProbeSchedulerSettingUpdateIn
from app.extensions.runtime.task_scheduler import task_scheduler_manager
from app.models.drive_account import DriveAccount
from app.services.drives.probe_schedule import get_or_create_drive_account_probe_scheduler_setting, update_drive_account_probe_scheduler_setting
from app.services.drives import authentication
from app.services.drives.auth_sessions import DriveAccountAuthSession
from app.services import audit
from app.services.drives.accounts import (
    create_drive_account,
    delete_drive_account,
    get_drive_account,
    list_drive_accounts,
    probe_drive_account,
    refresh_drive_account_profiles,
    serialize_drive_account,
    sign_in_drive_account,
    set_default_drive_account,
    set_drive_account_enabled,
    supported_drive_types,
    update_drive_account,
)

router = APIRouter()


def _out(item) -> DriveAccountOut:
    return DriveAccountOut(**serialize_drive_account(item))


@router.get('/auth/{session_id}', dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_READ))])
def get_auth_session_status(session_id: str):
    return authentication.require_session(session_id).status()


@router.get('', response_model=list[DriveAccountOut], dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_READ))])
def get_accounts(db: Session = Depends(get_db)):
    return [_out(item) for item in list_drive_accounts(db)]


def _probe_scheduler_out(item) -> DriveAccountProbeSchedulerSettingOut:
    return DriveAccountProbeSchedulerSettingOut(
        enabled=bool(getattr(item, "enabled", True)),
        crontab=str(getattr(item, "crontab", "0 4 * * *") or "0 4 * * *"),
        timezone=str(getattr(item, "timezone", "Asia/Shanghai") or "Asia/Shanghai"),
        enabled_only=bool(getattr(item, "enabled_only", True)),
    )


@router.get('/types', response_model=list[DriveTypeOut], dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_READ))])
def get_drive_types():
    return [DriveTypeOut(**item) for item in supported_drive_types()]


@router.get('/probe/scheduler', response_model=DriveAccountProbeSchedulerSettingOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_READ))])
def get_drive_account_probe_scheduler_setting(db: Session = Depends(get_db)):
    setting = get_or_create_drive_account_probe_scheduler_setting(db)
    db.commit()
    db.refresh(setting)
    return _probe_scheduler_out(setting)


@router.patch('/probe/scheduler', response_model=DriveAccountProbeSchedulerSettingOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def patch_drive_account_probe_scheduler_setting(request: Request, payload: DriveAccountProbeSchedulerSettingUpdateIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    setting = update_drive_account_probe_scheduler_setting(db, **payload.model_dump(exclude_unset=True))
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.probe_scheduler.update', target_type='drive_account_probe_scheduler_setting', target_id=str(setting.id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    task_scheduler_manager.commit_setting(db, setting)
    return _probe_scheduler_out(setting)


@router.post('', response_model=DriveAccountOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account(request: Request, payload: DriveAccountCreateIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    account = create_drive_account(db, **payload.model_dump())
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.create', target_type='drive_account', target_id=str(account.id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    db.refresh(account)
    return _out(account)


@router.patch('/{account_id}', response_model=DriveAccountOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def patch_account(request: Request, account_id: int, payload: DriveAccountUpdateIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    account = update_drive_account(db, account_id, **payload.model_dump(exclude_unset=True))
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.update', target_type='drive_account', target_id=str(account_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    db.refresh(account)
    return _out(account)


@router.patch('/{account_id}/status', response_model=DriveAccountOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def patch_account_status(request: Request, account_id: int, payload: DriveAccountStatusIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.enabled:
        account = probe_drive_account(db, account_id)
        if account.runtime_status != "active":
            account.enabled = False
            audit.write_audit_log(
                db,
                actor_user_id=current.user.id,
                action="drive_account.status",
                target_type="drive_account",
                target_id=str(account_id),
                ip=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
                success=False,
                detail=f"enabled=True probe=failed fail_count={getattr(account, 'probe_fail_count', 0) or 0} error={account.last_error or ''}",
            )
            db.commit()
            db.refresh(account)
            raise bad_request("DRIVE_ACCOUNT_PROBE_FAILED", "账号探测失败，无法启用", detail=account.last_error or "驱动初始化失败")
        account.enabled = True
        account.probe_fail_count = 0
        audit.write_audit_log(
            db,
            actor_user_id=current.user.id,
            action="drive_account.status",
            target_type="drive_account",
            target_id=str(account_id),
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            success=True,
            detail="enabled=True probe=ok",
        )
        db.commit()
        db.refresh(account)
        return _out(account)

    account = set_drive_account_enabled(db, account_id, False)
    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="drive_account.status",
        target_type="drive_account",
        target_id=str(account_id),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=True,
        detail="enabled=False",
    )
    db.commit()
    db.refresh(account)
    return _out(account)


@router.post('/{account_id}/default', response_model=DriveAccountOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account_default(request: Request, account_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    account = set_default_drive_account(db, account_id)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.default', target_type='drive_account', target_id=str(account_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    db.refresh(account)
    return _out(account)


@router.delete('/{account_id}', dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def delete_account(request: Request, account_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    delete_drive_account(db, account_id)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.delete', target_type='drive_account', target_id=str(account_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    return {'ok': True}


@router.post('/{account_id}/probe', response_model=DriveAccountOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account_probe(request: Request, account_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    account = probe_drive_account(db, account_id)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.probe', target_type='drive_account', target_id=str(account_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    db.refresh(account)
    return _out(account)


@router.post('/{account_id}/auth/start', response_model=DriveAccountOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account_auth_start(request: Request, account_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    account = probe_drive_account(db, account_id)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.auth_start', target_type='drive_account', target_id=str(account_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    db.refresh(account)
    return _out(account)


@router.post('/{account_id}/auth/qrcode/start', dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account_auth_qrcode_start(request: Request, account_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    session = authentication.start_qrcode(get_drive_account(db, account_id))
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.auth_qrcode_start', target_type='drive_account', target_id=str(account_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    return session.status()


def _finish_auth(
    request: Request, current: CurrentUser, db: Session,
    result: DriveAccount | DriveAccountAuthSession, action: str,
) -> DriveAccountOut:
    if isinstance(result, DriveAccountAuthSession):
        raise result.required_error()
    audit.write_audit_log(db, actor_user_id=current.user.id, action=action, target_type='drive_account', target_id=str(result.id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    db.refresh(result)
    return _out(result)


@router.post('/auth/{session_id}/qrcode/poll', response_model=DriveAccountOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account_auth_qrcode_poll(request: Request, session_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    result = authentication.poll_qrcode(db, session_id)
    if not isinstance(result, DriveAccountAuthSession):
        return _finish_auth(request, current, db, result, 'drive_account.auth_qrcode_confirm')
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.auth_qrcode_poll', target_type='drive_account', target_id=str(result.account_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    raise ApiError(
        code="DRIVE_ACCOUNT_AUTH_PENDING",
        message="扫码未完成",
        http_status=409,
        detail=json.dumps(result.status(), ensure_ascii=False),
    )


@router.post('/auth/{session_id}/captcha', response_model=DriveAccountOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account_auth_captcha_submit(request: Request, session_id: str, payload: DriveAccountCaptchaSubmitIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    result = authentication.submit_code(db, session_id, payload.code, method="captcha")
    return _finish_auth(request, current, db, result, 'drive_account.auth_captcha')


@router.post('/auth/{session_id}/sms/send', dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account_auth_sms_send(request: Request, session_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    account_id, result = authentication.send_sms(session_id)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.auth_sms_send', target_type='drive_account', target_id=str(account_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    return result


@router.post('/auth/{session_id}/sms/submit', response_model=DriveAccountOut, dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account_auth_sms_submit(request: Request, session_id: str, payload: DriveAccountSmsSubmitIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    result = authentication.submit_code(db, session_id, payload.code, method="sms")
    return _finish_auth(request, current, db, result, 'drive_account.auth_sms_submit')


@router.post('/{account_id}/sign-in', dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_account_sign_in(request: Request, account_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        result = sign_in_drive_account(db, account_id)
        audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.sign_in', target_type='drive_account', target_id=str(account_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
        db.commit()
        return result
    except ApiError as e:
        audit.write_audit_log(
            db,
            actor_user_id=current.user.id,
            action='drive_account.sign_in',
            target_type='drive_account',
            target_id=str(account_id),
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get('user-agent'),
            success=False,
            detail=f"{e.code}:{e.message}",
        )
        db.commit()
        raise
    except Exception as e:
        audit.write_audit_log(
            db,
            actor_user_id=current.user.id,
            action='drive_account.sign_in',
            target_type='drive_account',
            target_id=str(account_id),
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get('user-agent'),
            success=False,
            detail=str(e)[:500],
        )
        db.commit()
        raise ApiError(code="DRIVE_ACCOUNT_SIGN_IN_FAILED", message="签到失败", http_status=500, detail=str(e))


@router.post('/refresh-profiles', response_model=list[DriveAccountOut], dependencies=[Depends(require_permissions(DRIVE_ACCOUNT_WRITE))])
def post_refresh_profiles(request: Request, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    items = refresh_drive_account_profiles(db)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='drive_account.refresh_profiles', target_type='drive_account', target_id='*', ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    for item in items:
        db.refresh(item)
    return [_out(item) for item in items]
