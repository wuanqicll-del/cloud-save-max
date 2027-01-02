import logging
import os
import posixpath

from app.extensions.media.plex import PlexLibrary


logger = logging.getLogger(__name__)


class Plex(PlexLibrary):
    _logger = logger

    default_config = {
        "url": "",  # Plex服务器URL
        "token": "",  # Plex Token，可F12在请求中抓取
        "openlist_root_path": "",  # 同步目标目录在 Plex 中的路径前缀；如 OpenList /媒体/tv 在 Plex 中是 /quark/媒体/tv，则填 /quark
    }
    default_task_config = {
        "enable": True,  # 任务级开关
    }

    def __init__(self, **kwargs):
        self.plugin_name = self.__class__.__name__.lower()
        if kwargs:
            self._load_config(kwargs, self.plugin_name)
            if self.url and self.token and self.openlist_root_path and self.get_info():
                self.is_active = True

    def run(self, task, **kwargs):
        task_config = task.get("addition", {}).get(self.plugin_name, self.default_task_config) or {}
        if not bool(task_config.get("enable", True)):
            return

        target = task.get("target") if isinstance(task, dict) else None
        if not isinstance(target, dict):
            return

        target_path = str(target.get("path") or "").strip()
        if not target_path:
            return

        if self._libraries is None:
            self._libraries = self._get_libraries()

        rel = posixpath.normpath("/" + target_path.lstrip("/")).lstrip("/")
        full_path = os.path.normpath(os.path.join(self.openlist_root_path, rel)).replace("\\", "/")
        self.refresh(full_path)

    def refresh(self, folder_path):
        return self._refresh_libraries(folder_path, self._libraries or [])
