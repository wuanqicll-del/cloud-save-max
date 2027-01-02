from __future__ import annotations

import posixpath
import time
from typing import Any, Callable

from app.extensions.runtime.execution_log import ExecutionLog
from app.services.sync.source_cleanup import CleanupQueue

from .endpoints import FileMeta, SyncSpec, _join_openlist, _norm_rel, display_path
from .lifecycle import _CancelChecker
from .progress import SyncProgress
from .scan import cleanup_metadata
from .transfer import delete_at


class SourceCleanup:
    def __init__(
        self,
        queue: CleanupQueue,
        spec: SyncSpec,
        source_map: dict[str, FileMeta],
        target_map: dict[str, FileMeta],
        client,
        log: ExecutionLog,
    ):
        self.queue = queue
        self.spec = spec
        self.source_map = source_map
        self.target_map = target_map
        self.client = client
        self.log = log
        self.confirmed: set[str] = set()
        self.errors: dict[str, str] = {}
        self.copy_paths: dict[str, str] = {}

    def recover(self, cancel_checker: _CancelChecker) -> int:
        manifest = self.spec.manifest
        pending = self.queue.pending()
        if manifest is not None:
            pending = {rel: meta for rel, meta in pending.items()
                       if rel in manifest and (not manifest[rel] or meta[0] == manifest[rel])}
        if not pending:
            return 0
        self.log.section('核对上次未清理的源文件')
        cancel_checker.raise_if_cancelled(force=True)
        recovered, errors = self._clean_sources(pending, retry=True)
        if errors:
            raise RuntimeError(f'有 {len(errors)} 个源文件未能确认清理，请检查执行日志')
        return recovered

    def track(self, actions: list[dict[str, Any]]) -> None:
        self.copy_paths = {display_path(self.spec.target, a['dst_rel']): a['src_rel'] for a in actions
                           if a['kind'] == 'copy'}

    def record(self, path: str) -> None:
        rel = self.copy_paths[path]
        original = self.source_map[rel]
        try:
            self.queue.record(rel, original.size, original.modified_at)
            self.confirmed.add(rel)
        except Exception as exc:
            self.errors[rel] = f'无法保存清理记录，保留源文件: {exc}'

    def finish(self, progress: SyncProgress) -> None:
        if self.confirmed:
            self.log.set_stage('cleanup')
            self.log.section('核对并删除已传输的源文件')
            pending = {p: meta for p, meta in self.queue.pending().items() if p in self.confirmed}
            removed, errors = self._clean_sources(pending, heartbeat=progress.persist)
            progress.stats['deleted_files'] += removed
            self.errors.update(errors)
        for rel, message in self.errors.items():
            self.log.line(f'[fail] {rel} {message}')
            progress.update_file_row(display_path(self.spec.target, rel), action='copy', status='failed', message=message)
            progress.stats['failed_files'] += 1

    def _clean_sources(
        self, pending: dict[str, tuple[int, float]], *, retry: bool = False, heartbeat: Callable[[], None] | None = None,
    ) -> tuple[int, dict[str, str]]:
        source, target, strategy = self.spec.source, self.spec.target, self.spec.strategy
        groups: dict[str, list[str]] = {}
        errors: dict[str, str] = {}
        removed = 0
        for rel in pending:
            if not rel or rel != _norm_rel(rel) or rel == '..' or rel.startswith('../'):
                errors[rel] = '源文件相对路径无效'
                continue
            groups.setdefault(posixpath.dirname(rel), []).append(rel)

        for parent, rels in groups.items():
            try:
                sources = cleanup_metadata(self.client, source, parent, rels, strategy)
                targets = cleanup_metadata(self.client, target, parent, list(sources), strategy) if sources else {}
            except Exception as exc:
                self.log.line(f'目录核对失败，保留清理记录: {parent} {exc}')
                errors.update(dict.fromkeys(rels, '无法核实目录内容'))
                continue

            ready, expired = [], []
            for rel in rels:
                original = FileMeta(False, *pending[rel])
                current, dest = sources.get(rel), targets.get(rel)
                if current is None:
                    # The process may have exited after removal but before committing the receipt.
                    expired.append(rel)
                    self.source_map.pop(rel, None)
                elif current != original:
                    expired.append(rel)
                    errors[rel] = '源文件已变化，旧清理记录作废'
                elif retry and not original.modified_at:
                    errors[rel] = '无法确认上次传输后源文件是否变化，保留源文件'
                elif not dest or dest.is_dir or original.size < 0 or dest.size != original.size:
                    if retry and (not dest or strategy.overwrite) and current == self.source_map.get(rel) and dest == self.target_map.get(rel):
                        self.log.line(f'目标未完整收到，保留源文件并重新比对: {rel}')
                    else:
                        errors[rel] = '目标文件不存在或大小不符，保留源文件'
                else:
                    ready.append(rel)
            self.queue.forget(expired)

            for start in range(0, len(ready), 200):
                batch = ready[start:start + 200]
                if source.type == 'openlist':
                    try:
                        if strategy.request_interval_seconds > 0:
                            time.sleep(strategy.request_interval_seconds)
                        response = self.client.fs_remove(
                            _join_openlist(source.path, parent), [posixpath.basename(rel) for rel in batch],
                            allow_retry=False)
                        if str(response.get('code')) != '200':
                            raise RuntimeError('未确认批量删除成功')
                        done = batch
                    except Exception as exc:
                        # AList can remove a prefix of the batch before reporting an error.
                        self.log.line(f'批量删除异常，重新核对源目录: {parent} {exc}')
                        try:
                            remaining = cleanup_metadata(self.client, source, parent, batch, strategy)
                        except Exception as check_error:
                            self.log.line(f'无法复查源目录: {check_error}')
                            remaining = dict.fromkeys(batch)
                        done = [rel for rel in batch if rel not in remaining]
                        errors.update(dict.fromkeys(remaining, '源文件未确认删除，保留记录下次重试'))
                else:
                    done = []
                    for rel in batch:
                        try:
                            if delete_at(self.client, source, rel, expected=sources[rel]) != 'success':
                                raise RuntimeError('未确认删除源文件')
                            done.append(rel)
                        except Exception as exc:
                            errors[rel] = f'源文件清理未完成: {exc}'
                self.queue.forget(done)
                for rel in done:
                    self.source_map.pop(rel, None)
                    self.target_map[rel] = targets[rel]
                    self.log.line(f'[ok] 已删除源文件: {rel}')
                removed += len(done)
                if heartbeat:
                    heartbeat()
        if retry:
            for rel, message in errors.items():
                self.log.line(f'[fail] {rel} {message}')
        return removed, errors
