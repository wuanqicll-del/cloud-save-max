from typing import Any


class DirectoryReadError(RuntimeError):
    """Safe to show in web, bot and task error messages."""


def _baidu_error(reason: object) -> DirectoryReadError:
    # Transport exceptions and adapter messages can include private request URLs.
    if '限流' in str(reason):
        return DirectoryReadError('百度请求被限流，请稍后重试')
    if '分页' in str(reason):
        return DirectoryReadError('百度目录分页不完整，请稍后重试')
    return DirectoryReadError('百度目录读取失败，请稍后重试')


def directory_fids(adapter, paths: list[str], **options) -> list[dict[str, Any]]:
    try:
        return adapter.get_fids(paths, **options) or []
    except Exception as exc:
        if getattr(adapter, 'DRIVE_TYPE', None) != 'baidu':
            raise
        raise _baidu_error(exc) from exc


def directory_items(adapter, fid: str, max_items: int, **options) -> list[dict[str, Any]]:
    baidu = getattr(adapter, 'DRIVE_TYPE', None) == 'baidu'
    try:
        listing = adapter.ls_dir(fid, max_items=max_items, **options) or {}
    except Exception as exc:
        if not baidu:
            raise
        raise _baidu_error(exc) from exc
    if baidu:
        data = listing.get('data') if isinstance(listing, dict) else None
        if (not isinstance(data, dict) or not isinstance(data.get('list'), list)
                or listing.get('code') not in (0, '0')):
            raise _baidu_error(listing.get('message') if isinstance(listing, dict) else None)
    if options.get('strict') and (listing.get('code') != 0 or not isinstance((listing.get('data') or {}).get('list'), list)):
        raise RuntimeError('115 保存目录读取失败，保留上次进度')
    return (listing.get('data') or {}).get('list') or []
