import logging
import os
import posixpath
from pathlib import Path

from app.extensions.media.alist_strm import VIDEO_EXTENSIONS, OpenListStrmGenerator
from app.services.sync.paths import join_openlist, normalize_relative, sync_root_path


logger = logging.getLogger(__name__)


class Alist_strm_gen(OpenListStrmGenerator):
    _logger = logger
    video_exts = list(VIDEO_EXTENSIONS)
    default_config = {
        "url": "",  # Alist服务器URL
        "token": "",  # Alist服务器Token
        "storage_id": "",  # Alist存储ID 或 /挂载路径:/目标端点根目录 (推荐)
        "strm_save_dir": "/media",  # strm文件保存目录
        "strm_replace_host": "",  # 替换的 strm 服务器地址
    }
    default_task_config = {
        "auto_gen": True,  # 是否自动动生成 strm 文件
    }

    def run(self, task, **kwargs):
        task_config = task.get("addition", {}).get(self.plugin_name, self.default_task_config)
        if not task_config.get("auto_gen"):
            return

        target = task.get("target") if isinstance(task, dict) else None
        target_type = ""
        savepath = ""
        if isinstance(target, dict):
            target_type = str(target.get("type") or "").lower().strip()
        if isinstance(target, dict) and target_type == "openlist":
            savepath = str(target.get("path") or "").strip()
        if not savepath or not self.storage_mount_path:
            if target_type == "local":
                rel = normalize_relative(target.get("path"))
                if not rel:
                    return
                root = str(getattr(self, "root_dir", "") or "").strip() or "/"
                savepath = join_openlist(root, rel)
            else:
                return
        if target_type not in {"openlist", "local"}:
            return
        mapped = self._map_task_savepath(savepath)
        if not mapped:
            return
        tree = kwargs.get("tree")
        delta_files = self._extract_changed_openlist_video_files(tree, root_openlist_path=savepath, mapped_openlist_path=mapped, target_type=target_type, target_rel=str(target.get("path") or "") if isinstance(target, dict) else "")
        if delta_files:
            self._refresh_openlist_dirs(delta_files)
            for fp in delta_files:
                self.generate_strm(fp, {})
            return

        if target_type == "openlist":
            self.check_dir(mapped)
            return
        self._check_local_dir(sync_root_path() / normalize_relative(target.get("path")), mapped_openlist_path=mapped)

    def _extract_changed_openlist_video_files(
        self,
        tree,
        *,
        root_openlist_path: str,
        mapped_openlist_path: str,
        target_type: str,
        target_rel: str,
    ) -> list[str]:
        if not tree:
            return []
        root_openlist_path = self._norm_path(root_openlist_path)
        out: list[str] = []
        seen: set[str] = set()
        try:
            nodes = tree.all_nodes()
        except Exception:
            return []
        for node in nodes:
            data = getattr(node, "data", None)
            if not isinstance(data, dict):
                continue
            if bool(data.get("is_dir")):
                continue
            action = str(data.get("action") or "").lower()
            status = str(data.get("status") or "").lower()
            if action != "copy" or status != "success":
                continue
            path = str(data.get("path") or "").strip()
            if not path:
                continue
            openlist_file_path = None
            if target_type == "openlist":
                if not path.startswith("/"):
                    continue
                if not self._norm_path(path).startswith(root_openlist_path):
                    continue
                openlist_file_path = path
            elif target_type == "local":
                rel_base = normalize_relative(target_rel)
                prefix = posixpath.normpath(posixpath.join("data", "sync", rel_base)).rstrip("/")
                if not path.startswith(prefix):
                    continue
                suffix = path[len(prefix) :].lstrip("/")
                if not suffix:
                    continue
                openlist_file_path = join_openlist(mapped_openlist_path, suffix)
            if not openlist_file_path:
                continue
            ext = openlist_file_path.rsplit(".", 1)[-1].lower() if "." in openlist_file_path else ""
            if ext not in self.video_exts:
                continue
            if openlist_file_path in seen:
                continue
            seen.add(openlist_file_path)
            out.append(openlist_file_path)
        return out

    def _refresh_openlist_dirs(self, file_paths: list[str]) -> None:
        if not self.client:
            return
        dirs: set[str] = set()
        for p in file_paths:
            parent = posixpath.dirname(str(p))
            if not parent:
                continue
            dirs.add(self._norm_path(parent))
        for d in sorted(dirs):
            try:
                self.client.fs_list(d, refresh=True, page=1, per_page=1)
            except Exception:
                continue

    def _check_local_dir(self, path: Path, *, mapped_openlist_path: str) -> None:
        try:
            base = path.resolve()
        except Exception:
            base = path
        if not base.exists() or not base.is_dir():
            return
        for root, _dirs, files in os.walk(str(base)):
            for name in files:
                ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext not in self.video_exts:
                    continue
                full = Path(root) / name
                try:
                    rel = full.relative_to(base).as_posix()
                except Exception:
                    rel = name
                openlist_file_path = join_openlist(mapped_openlist_path, rel)
                self.generate_strm(openlist_file_path, {})
