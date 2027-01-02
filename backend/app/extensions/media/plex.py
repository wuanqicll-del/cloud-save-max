import os
from logging import Logger

import requests


class PlexLibrary:
    _logger: Logger
    default_config: dict
    is_active = False
    _libraries = None

    def _load_config(self, options, name):
        for key in self.default_config:
            if key in options:
                setattr(self, key, options[key])
            else:
                self._logger.warning("%s 模块缺少必要参数: %s", name, key)

    def _headers(self):
        return {"Accept": "application/json", "X-Plex-Token": self.token}

    def get_info(self):
        headers = self._headers()
        try:
            response = requests.get(f"{self.url}/", headers=headers)
            if response.status_code == 200:
                _ = response.json()["MediaContainer"]
                return True
            self._logger.warning("Plex媒体库: 连接失败 状态码：%s", response.status_code)
        except Exception as e:
            self._logger.exception("获取Plex媒体库信息出错: %s", e)
        return False

    def _get_libraries(self):
        url = f"{self.url}/library/sections"
        headers = self._headers()
        try:
            response = requests.get(url, headers=headers)
            if response.status_code == 200:
                return response.json()["MediaContainer"].get("Directory", [])
            self._logger.warning("🎞️ 获取Plex媒体库信息失败 状态码：%s", response.status_code)
        except Exception as e:
            self._logger.exception("获取Plex媒体库信息出错: %s", e)
        return []

    def _refresh_libraries(self, folder_path, libraries):
        if not folder_path:
            return False
        headers = self._headers()
        try:
            for library in libraries:
                for location in library.get("Location", []):
                    if os.path.commonpath([folder_path, location["path"]]) != location["path"]:
                        continue
                    url = f"{self.url}/library/sections/{library['key']}/refresh?path={folder_path}"
                    response = requests.get(url, headers=headers)
                    if response.status_code == 200:
                        return True
                    self._logger.warning("🎞️ 刷新Plex媒体库：刷新请求失败 状态码：%s", response.status_code)
            self._logger.warning("🎞️ 刷新Plex媒体库：%s 未找到匹配的媒体库", folder_path)
        except Exception as e:
            self._logger.exception("刷新Plex媒体库出错: %s", e)
        return False
