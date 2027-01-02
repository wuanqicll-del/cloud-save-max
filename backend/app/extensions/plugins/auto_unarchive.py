import logging
import os
import re
import time
from collections import defaultdict, deque


logger = logging.getLogger(__name__)


class _IncompleteListing(RuntimeError):
    pass


class Auto_unarchive:
    default_config = {
        "tips_": "自动云解压(zip|rar|7z)到保存目录，在任务插件选项中启用，该功能需SVIP支持",
        "global_enable": False,  # 是否全局开启自动解压
        "max_concurrent": 3,  # 限制同时解压的任务数
    }

    default_task_config = {
        "enable": False,  # 是否自动解压
        "auto_clean": True,  # 是否自动删除原始文件
        "auto_clean_zipdir": True,
    }

    is_active = True  # 默认全局激活，由任务配置中开启

    def __init__(self, **kwargs):
        self.plugin_name = self.__class__.__name__.lower()
        if kwargs:
            for key, _ in self.default_config.items():
                if key in kwargs:
                    setattr(self, key, kwargs[key])

    @staticmethod
    def is_archive(name):
        return bool(re.search(r"\.(zip|rar|7z)$", name, re.I))

    def enabled_for(self, task):
        config = task.get('addition', {}).get(self.plugin_name, self.default_task_config)
        return str(self.global_enable).lower() == 'true' or bool(config.get('enable'))

    @staticmethod
    def _renamer(task):
        from app.extensions.runtime.magic_rename import MagicRename
        pattern = str(task.get('pattern') or '').strip()
        replace = str(task.get('replace') or '').strip()
        if not pattern and not replace:
            return None
        mr = MagicRename()
        mr.set_taskname(str(task.get('taskname') or '').strip())
        mr._resolved_pattern, mr._resolved_replace = mr.magic_regex_conv(pattern, replace)
        return mr

    @staticmethod
    def _listing(account, folder):
        response = account.ls_dir(folder, max_items=0)
        items = (response.get('data') or {}).get('list')
        if response.get('code') != 0 or not isinstance(items, list):
            raise RuntimeError('无法核对网盘解压目录')
        total = (response.get('metadata') or {}).get('_total')
        if total is not None and int(total) != len(items):
            raise _IncompleteListing('网盘解压目录返回不完整')
        return items

    def _confirmed_listing(self, account, folder, deadline, check):
        while True:
            try:
                items = self._listing(account, folder)
                issue = check(items)
                if not issue:
                    return items
            except _IncompleteListing as exc:
                issue = str(exc)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(3, remaining))
            if time.monotonic() >= deadline:
                break
        raise RuntimeError(f'网盘解压核对超时，已保留原包：{issue}')

    @staticmethod
    def _folder_issue(items):
        if not items:
            return '解压目录为空'
        if any(i.get('dir') for i in items):
            raise RuntimeError('解压目录含子目录，已保留原包')
        if any(not i.get('fid') or not i.get('file_name') or i.get('size') is None for i in items):
            return '解压文件信息不完整'

    def _manifest_issue(self, items, manifest, expected_ids, jobs):
        by_name = self._index_names(items)
        for name, size in manifest.items():
            matches = by_name.get(name)
            if not matches:
                return f'保存目录中未找到文件：{name}'
            if len(matches) != 1 or matches[0].get('dir'):
                return f'保存目录同名冲突：{name}'
            item = matches[0]
            if str(item.get('fid')) != expected_ids[name]:
                return f'文件 ID 不一致：{name}'
            if item.get('size') is None or int(item['size']) != size:
                return f'文件大小不一致：{name}（预期 {size}，实际 {item.get("size")}）'
        for name, job in jobs.items():
            matches = by_name.get(name, ())
            if not matches and job.get('verified'):
                continue
            if len(matches) != 1 or matches[0].get('dir') or str(matches[0].get('fid')) != job['fid']:
                return f'未能唯一确认原压缩包及文件 ID：{name}'

    def _extract_jobs(self, account, jobs, checkpoint):
        waiting = deque(name for name, job in jobs.items() if not job.get('folder') and not job.get('id'))
        active = [name for name, job in jobs.items() if not job.get('folder') and job.get('id')]
        deadline = time.monotonic() + 600

        def remaining():
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                raise RuntimeError('自动解压超时（整批10分钟），已保留原包')
            return seconds

        limit = max(1, int(self.max_concurrent))
        while waiting or active:
            throttled = False
            while waiting and len(active) < limit:
                remaining()
                name = waiting.popleft()
                job = jobs[name]
                if job.get('submitting'):
                    raise RuntimeError(f'上次解压提交结果未知，请先核对网盘任务：{name}')
                job['submitting'] = True
                checkpoint()
                try:
                    timeout = remaining()
                except RuntimeError:
                    job.pop('submitting')
                    raise
                res = account.unarchive(job['fid'], '0', timeout=timeout)
                if int(res.get('status') or 0) >= 500:
                    remaining()
                    raise RuntimeError(f'解压提交结果未知，请先核对网盘任务：{name}')
                if res.get('code') not in (0, None):
                    job.pop('submitting')
                    checkpoint()
                    if 'concurrent' in str(res.get('message', '')).lower():
                        throttled = True
                        waiting.appendleft(name)
                        break
                    raise RuntimeError(f'网盘解压提交失败：{name} {res.get("message", "")}')
                task_id = (res.get('data') or {}).get('task_id')
                if res.get('code') != 0 or not task_id:
                    raise RuntimeError(f'网盘未确认解压任务号：{name}')
                job.update(id=task_id)
                job.pop('submitting')
                checkpoint()
                active.append(name)
            for name in active[:]:
                job = jobs[name]
                res = account.query_task(job['id'], poll_once=True, timeout=remaining())
                remaining()
                data = res.get('data') or {}
                if res.get('status') != 200 or data.get('status') is None:
                    raise RuntimeError(f'无法确认网盘解压状态：{name}')
                result = data.get('unarchive_result') or {}
                if data['status'] in (-1, 4):
                    job.pop('id')
                    checkpoint()
                    raise RuntimeError(f'网盘解压失败：{name} {result.get("message") or data.get("message") or ""}')
                if data['status'] != 2:
                    continue
                roots = result.get('list') or []
                if (len(roots) != 1 or roots[0].get('file_name') != os.path.splitext(name)[0]
                        or not roots[0].get('fid') or str(roots[0]['fid']) == '0'):
                    raise RuntimeError(f'未能唯一确认网盘解压目录：{name}')
                job['folder'] = str(roots[0]['fid'])
                checkpoint()
                active.remove(name)
            if active or throttled:
                time.sleep(min(5, remaining()))

    @staticmethod
    def _index_names(items):
        by_name = defaultdict(list)
        for item in items:
            name = item.get('file_name')
            if isinstance(name, str):
                by_name[name].append(item)
        return by_name

    def extract_batch(self, task, account, target, intent, archives, checkpoint):
        # Persist the remote identities, not a before/after directory difference.
        current = self._listing(account, target)
        jobs = intent.setdefault('unarchive', {})
        plain = {}
        plain_ids = {}
        current_files = self._index_names(i for i in current if not i.get('dir'))
        for name in intent['names']:
            matches = current_files.get(name, ())
            if name in jobs and jobs[name].get('verified') and not matches:
                continue
            if len(matches) != 1 or not matches[0].get('fid'):
                raise RuntimeError(f'网盘保存目录未确认本批文件：{name}')
            item = matches[0]
            expected = intent.get('sizes', {}).get(name)
            if expected and int(item.get('size') or 0) != expected:
                raise RuntimeError(f'资源盘同名文件大小与转存计划不符，暂不解压：{name}')
            if name not in archives:
                plain[name] = int(item['size'])
                plain_ids[name] = str(item['fid'])
                continue
            fid = str(item['fid'])
            if jobs.setdefault(name, {'fid': fid})['fid'] != fid:
                raise RuntimeError(f'原压缩包已变化：{name}')
        self._extract_jobs(account, jobs, checkpoint)
        # Share one visibility window across the batch; never replay cloud writes while polling.
        deadline = time.monotonic() + 60
        mr = self._renamer(task)
        outputs = {}
        occupied = {i.get('file_name'): str(i.get('fid')) for i in current}
        folders = {job['folder'] for job in jobs.values()}
        archive_ids = {job['fid'] for job in jobs.values()}
        if len(folders) != len(jobs) or target in folders or folders & archive_ids:
            raise RuntimeError('解压目录与保存位置冲突')
        reserved = folders | archive_ids | {target, '0'}
        for job in jobs.values():
            folder = job['folder']
            if 'outputs' not in job:
                items = self._confirmed_listing(account, folder, deadline, self._folder_issue)
                files = []
                for item in items:
                    src = item['file_name']
                    dst = (mr.sub(mr._resolved_pattern, mr._resolved_replace, src) if mr else None) or src
                    if (self.is_archive(src) or self.is_archive(dst) or dst.strip() != dst or dst in ('.', '..')
                            or '/' in dst or '\\' in dst):
                        raise RuntimeError(f'无法安全传输解压文件：{src}')
                    files.append(dict(fid=str(item['fid']), src=src, name=dst, size=int(item['size'])))
                job['outputs'] = files
                checkpoint()
            for f in job['outputs']:
                if f['fid'] in reserved:
                    raise RuntimeError(f'解压文件 ID 与原包或目录冲突：{f["name"]}')
                if (f['fid'] in outputs or f['name'] in plain or any(occupied.get(n, f['fid']) != f['fid']
                        for n in (f['src'], f['name']))):
                    raise RuntimeError(f'解压文件同名冲突：{f["name"]}')
                occupied[f['src']] = occupied[f['name']] = f['fid']
                outputs[f['fid']] = f

        saved = {str(i.get('fid')): i for i in current}
        missing = [fid for fid in outputs if fid not in saved]
        if missing and account.move_files(missing, target).get('code') != 0:
            raise RuntimeError('网盘解压文件移动失败，已保留原包')
        for fid, f in outputs.items():
            name = saved[fid]['file_name'] if fid in saved else f['src']
            if name != f['name'] and (name != f['src'] or account.rename(fid, f['name']).get('code') != 0):
                raise RuntimeError(f'网盘解压文件重命名失败：{f["name"]}')
        manifest = {**plain, **{f['name']: f['size'] for f in outputs.values()}}
        expected_ids = {**plain_ids, **{f['name']: fid for fid, f in outputs.items()}}
        final = self._confirmed_listing(account, target, deadline,
                                        lambda items: self._manifest_issue(items, manifest, expected_ids, jobs))
        # A previous cleanup may have finished before the transfer checkpoint was committed.
        if intent.get('cleanup_done'):
            return manifest
        cfg = task.get('addition', {}).get(self.plugin_name, self.default_task_config)
        clean = cfg.get('auto_clean', True)
        if clean:
            present = {(item.get('file_name'), str(item.get('fid'))) for item in final if not item.get('dir')}
            pending = {name: job for name, job in jobs.items() if (name, job['fid']) in present}
        else:
            pending = {name: job for name, job in jobs.items() if not job.get('cleaning_folder')}
        for job in pending.values():
            self._confirmed_listing(account, job['folder'], deadline,
                                    lambda items: '解压目录仍有文件' if items else None)
        cleanup = []
        for name, job in pending.items():
            job['verified'] = True
            if clean:
                cleanup.append(job['fid'])
            if not clean or cfg.get('auto_clean_zipdir', False):
                cleanup.append(job['folder'])
                job['cleaning_folder'] = True
            elif account.rename(job['folder'], name).get('code') != 0:
                raise RuntimeError(f'网盘解压目录占位失败：{name}')
        checkpoint()
        if cleanup and account.delete(cleanup).get('code') != 0:
            raise RuntimeError('网盘解压清理失败，已保留解压结果')
        intent['cleanup_done'] = True
        checkpoint()
        return manifest

    def run(self, task, **kwargs):
        if not self.enabled_for(task):
            return task
        account = kwargs.get('account')
        tree = kwargs.get('tree')
        if tree is None or account is None:
            return task
        drive = getattr(account, 'DRIVE_TYPE', '')
        if drive and drive not in ('quark', 'uc'):
            logger.warning('[%s] %s 网盘未适配云解压，跳过插件执行', task.get('taskname'), drive)
            return task

        # Bind ordinary jobs to the transfer receipts, never just the destination names.
        jobs = {}
        seen = set()
        for node in tree.all_nodes():
            data = node.data
            if not data or data.get('is_dir'):
                continue
            name = data.get('file_name_re') or data.get('file_name')
            if not (self.is_archive(name or '') or self.is_archive(data.get('file_name') or '')):
                continue
            fid = str(data.get('fid') or '').strip()
            if not fid or fid == '0' or fid in seen or name in jobs:
                raise RuntimeError(f'压缩包转存回执缺失或重复，暂不解压：{name}')
            jobs[name] = {'fid': fid}
            seen.add(fid)
        if not jobs:
            return task

        path = re.sub(r'/+', '/', '/' + task['savepath'])
        paths = getattr(account, 'savepath_fid', {})
        target = paths.get(path) or paths.get(path.rstrip('/') or '/')
        if not target:
            raise RuntimeError('未确认云解压保存目录，已保留原包')
        intent = {'names': list(jobs), 'unarchive': jobs}
        self.extract_batch(task, account, str(target), intent, jobs, lambda: None)
        return task
