import logging

from app.extensions.media.emby import EmbyLibrary


logger = logging.getLogger(__name__)


class Emby(EmbyLibrary):
    _logger = logger
    default_config = {
        "url": "",  # Emby服务器地址
        "token": "",  # Emby服务器token
    }
    default_task_config = {
        "try_match": True,  # 是否尝试匹配
        "media_id": "",  # 媒体ID，当为0时不刷新
    }

    @staticmethod
    def _media_name(task):
        return str(task.get("name") or "").strip()
