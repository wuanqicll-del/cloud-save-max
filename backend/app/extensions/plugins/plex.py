import os
import logging

from app.extensions.media.plex import PlexLibrary


logger = logging.getLogger(__name__)


class Plex(PlexLibrary):
    _logger = logger

    default_config = {
        "url": "",  # Plex服务器URL
        "token": "",  # Plex Token，可F12在请求中抓取
        "quark_root_path": "",  # 夸克根目录在Plex中的路径；假设夸克目录/media/tv在plex中对应的路径为/quark/media/tv，则为/quark
    }

    def __init__(self, **kwargs):
        if kwargs:
            self._load_config(kwargs, self.__class__.__name__)
            if self.url and self.token and self.quark_root_path and self.get_info():
                self.is_active = True

    def run(self, task, **kwargs):
        if task.get("savepath"):
            if self._libraries is None:
                self._libraries = self._get_libraries()
            full_path = os.path.normpath(
                os.path.join(self.quark_root_path, task["savepath"].lstrip("/"))
            ).replace("\\", "/")
            self.refresh(full_path)

    def refresh(self, folder_path):
        return self._refresh_libraries(folder_path, self._libraries)
