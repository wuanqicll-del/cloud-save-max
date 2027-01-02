#!/usr/bin/python3
# -*- encoding: utf-8 -*-
import logging

from app.extensions.media.alist_strm import VIDEO_EXTENSIONS, OpenListStrmGenerator


logger = logging.getLogger(__name__)


class Alist_strm_gen(OpenListStrmGenerator):
    _logger = logger
    video_exts = list(VIDEO_EXTENSIONS)
    default_config = {
        "tips_alist_refresh": "该插件需与 alist 刷新插件配合使用，否则可能出现 alist 未刷新导致无法生成 strm 的问题！",
        "url": "",  # OpenList/Alist 服务器 URL
        "token": "",  # OpenList/Alist 服务器 Token
        "storage_id": "",  # OpenList 存储ID(数字) 或 /挂载路径:/任务保存路径根目录(推荐)
        "strm_save_dir": "/media",  # 生成的 strm 文件保存的路径
        "strm_replace_host": "",  # strm 文件内链接的主机地址 （可选，缺省时=url）
    }
    default_task_config = {
        "auto_gen": True,  # 是否自动生成 strm 文件
    }

    def run(self, task, **kwargs):
        task_config = task.get("addition", {}).get(
            self.plugin_name, self.default_task_config
        )
        if not task_config.get("auto_gen"):
            return
        savepath = str(task.get("savepath") or "")
        if not savepath or not self.storage_mount_path:
            return
        mapped = self._map_task_savepath(savepath)
        if not mapped:
            return
        self.check_dir(mapped)
