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
            raise RuntimeError('无法核对夸克解压目录')
        total = (response.get('metadata') or {}).get('_total')
        if total is not None and int(total) != len(items):
            raise _IncompleteListing('夸克解压目录返回不完整')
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
        raise RuntimeError(f'夸克解压核对超时，已保留原包：{issue}')

    @staticmethod
    def _folder_issue(items):
        if not items:
            return '解压目录为空'
        if any(i.get('dir') for i in items):
            raise RuntimeError('解压目录含子目录，已保留原包')
        if any(not i.get('fid') or not i.get('file_name') or i.get('size') is None for i in items):
            return '解压文件信息不完整'

    def _manifest_issue(self, items, manifest, expected_ids):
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

    def _extract_jobs(self, account, jobs, checkpoint):
        waiting = deque(name for name, job in jobs.items() if not job.get('folder') and not job.get('id'))
        active = [name for name, job in jobs.items() if not job.get('folder') and job.get('id')]
        deadline = time.monotonic() + 600

        def remaining():
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                raise RuntimeError('夸克自动解压超时（整批10分钟），已暂停后续同步，保留进度待续接')
            return seconds

        limit = max(1, int(self.max_concurrent))
        while waiting or active:
            while waiting and len(active) < limit:
                remaining()
                name = waiting.popleft()
                job = jobs[name]
                if job.get('submitting'):
                    raise RuntimeError(f'上次解压提交结果未知，请核对夸克任务后重置：{name}')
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
                    raise RuntimeError(f'解压提交结果未知，请核对夸克任务后重置：{name}')
                if res.get('code') not in (0, None):
                    job.pop('submitting')
                    checkpoint()
                    raise RuntimeError(f'夸克解压提交失败：{name} {res.get("message", "")}')
                task_id = (res.get('data') or {}).get('task_id')
                if res.get('code') != 0 or not task_id:
                    raise RuntimeError(f'夸克未确认解压任务号：{name}')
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
                    raise RuntimeError(f'无法确认夸克解压状态：{name}')
                result = data.get('unarchive_result') or {}
                if data['status'] == 4:
                    job.pop('id')
                    checkpoint()
                    raise RuntimeError(f'夸克解压失败：{name} {result.get("message") or data.get("message") or ""}')
                if data['status'] != 2:
                    continue
                roots = result.get('list') or []
                if (len(roots) != 1 or roots[0].get('file_name') != os.path.splitext(name)[0]
                        or not roots[0].get('fid') or str(roots[0]['fid']) == '0'):
                    raise RuntimeError(f'未能唯一确认夸克解压目录：{name}')
                job['folder'] = str(roots[0]['fid'])
                checkpoint()
                active.remove(name)
            if active:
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
                raise RuntimeError(f'夸克保存目录未确认本批文件：{name}')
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
        folders = set()
        archive_ids = {v['fid'] for v in jobs.values()}
        for job in jobs.values():
            folder = job['folder']
            if folder == target or folder in folders or folder in archive_ids:
                raise RuntimeError('解压目录与保存位置冲突')
            folders.add(folder)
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
                if (f['fid'] in outputs or f['name'] in plain or any(occupied.get(n, f['fid']) != f['fid']
                        for n in (f['src'], f['name']))):
                    raise RuntimeError(f'解压文件同名冲突：{f["name"]}')
                occupied[f['src']] = occupied[f['name']] = f['fid']
                outputs[f['fid']] = f

        saved = {str(i.get('fid')): i for i in current}
        missing = [fid for fid in outputs if fid not in saved]
        if missing and account.move_files(missing, target).get('code') != 0:
            raise RuntimeError('夸克解压文件移动失败，已保留原包')
        for fid, f in outputs.items():
            name = saved[fid]['file_name'] if fid in saved else f['src']
            if name != f['name'] and (name != f['src'] or account.rename(fid, f['name']).get('code') != 0):
                raise RuntimeError(f'夸克解压文件重命名失败：{f["name"]}')
        manifest = {**plain, **{f['name']: f['size'] for f in outputs.values()}}
        expected_ids = {**plain_ids, **{f['name']: fid for fid, f in outputs.items()}}
        final = self._confirmed_listing(account, target, deadline,
                                        lambda items: self._manifest_issue(items, manifest, expected_ids))
        # A previous cleanup may have finished before the transfer checkpoint was committed.
        if intent.get('cleanup_done'):
            return manifest
        cfg = task.get('addition', {}).get(self.plugin_name, self.default_task_config)
        clean = cfg.get('auto_clean', True)
        cleanup = []
        for name, job in jobs.items():
            job['verified'] = True
            if clean:
                if not any(str(i.get('fid')) == job['fid'] and i.get('file_name') == name for i in final):
                    continue
                cleanup.append(job['fid'])
            if not clean or cfg.get('auto_clean_zipdir', False):
                if job.get('cleaning_folder') and not clean:
                    continue
                if not self._listing(account, job['folder']):
                    cleanup.append(job['folder'])
                    job['cleaning_folder'] = True
            elif account.rename(job['folder'], name).get('code') != 0:
                raise RuntimeError(f'夸克解压目录占位失败：{name}')
        checkpoint()
        if cleanup and account.delete(cleanup).get('code') != 0:
            raise RuntimeError('夸克解压清理失败，已保留解压结果')
        intent['cleanup_done'] = True
        checkpoint()
        return manifest

    def run(self, task, **kwargs):
        account = kwargs.get("account")
        tree = kwargs.get("tree")

        task_config = task.get("addition", {}).get(self.plugin_name, self.default_task_config)

        if not self.enabled_for(task):
            return task

        # 任务配置中是否自动删除原始文件
        self.auto_clean = task_config.get("auto_clean", True)
        self.auto_clean_zipdir = task_config.get("auto_clean_zipdir", False)

        try:
            savepath = re.sub(r"/{2,}", "/", f"/{task['savepath']}").rstrip("/")
            target_pdir_fid = account.savepath_fid.get(savepath) if hasattr(account, "savepath_fid") else None

            if not target_pdir_fid:
                logger.warning("🟨 [%s] 未找到保存目录 fid，跳过云解压：%s", task.get("taskname", ""), savepath)
                return task

            drive_type = getattr(account, "DRIVE_TYPE", "") or ("quark" if account.__class__.__name__ == "Quark" else "")
            if drive_type and drive_type not in {"quark", "uc"}:
                logger.warning("⚠️ [%s] %s 网盘未适配云解压，跳过插件执行", task["taskname"], drive_type)
                return task

            # 获取待解压节点列表
            wait_list = deque(
                node
                for node in tree.all_nodes()
                if node.data
                and not node.data.get("is_dir")
                and self.is_archive(node.tag)
            )
            if not wait_list:
                return task

            # 加载重命名规则
            try:
                mr = self._renamer(task)
            except Exception:
                mr = None

            active_tasks = []  # 正在解压队列
            all_move_fids = []
            all_rename_ops = []  # (fid, new_name)
            all_cleanup_fids = []


            while wait_list or active_tasks:

                while len(active_tasks) < int(self.max_concurrent) and wait_list:
                    node = wait_list.popleft()
                    zip_fid = node.data["fid"]
                    zip_name = node.data["file_name_re"]
                    main_name = os.path.splitext(zip_name)[0]

                    # 解压到根目录
                    res = account.unarchive(zip_fid, "0")
                    if res.get("code") == 0:
                        task_id = res["data"]["task_id"]
                        active_tasks.append(
                            {
                                "task_id": task_id,
                                "zip_fid": zip_fid,
                                "main_name": main_name,
                                "zip_name": zip_name,
                            }
                        )
                    else:
                        logger.warning("  ❌ 提交失败: %s (%s)", zip_name, res.get("message"))
                        if "concurrent" in res.get("message", ""):
                            wait_list.appendleft(node)
                            break
                    time.sleep(1)

                for p_task in active_tasks[:]:
                    q_res = account.query_task(p_task["task_id"])

                    q_status = q_res.get("status")
                    q_data = q_res.get("data") or {}
                    if q_status == 200 and q_data.get("status") == 2:
                        self._process_files(
                            account,
                            p_task,
                            q_res,
                            target_pdir_fid,
                            mr,
                            all_move_fids,
                            all_rename_ops,
                            all_cleanup_fids,
                        )
                        active_tasks.remove(p_task)
                    elif q_status == 200 and q_data.get("status") == 4:
                        err_msg = (q_data.get("unarchive_result") or {}).get("message") or q_data.get("message") or "解压失败"
                        logger.warning("  ❌ 解压失败: %s %s", p_task["zip_name"], err_msg)
                        active_tasks.remove(p_task)
                    elif q_status != 200:
                        logger.warning("  ⚠️ 查询失败: %s %s", p_task["zip_name"], q_res.get("message", ""))
                        active_tasks.remove(p_task)

                if active_tasks:
                    time.sleep(5)

            # 批量移动文件到保存目录
            if all_move_fids:
                if account.move_files(all_move_fids, target_pdir_fid).get("code") == 0:
                    # 移动后执行重命名
                    for fid, new_name in all_rename_ops:
                        try:
                            account.rename(fid, new_name)
                        except Exception as e:
                            logger.warning("  ❌ 重命名失败: %s (%s)", new_name, e)
                    # 清理
                    if all_cleanup_fids:
                        if account.delete(all_cleanup_fids):
                            pass
                else:
                    logger.warning("  ❌ 移动文件失败")

        except Exception as e:
            logger.exception("❌ 运行异常: %s", e)
        return task

    def _process_files(self, account, p_task, q_res, target_fid, mr, move_list, rename_ops, clean_list):
        """处理解压后的文件"""
        # 获取解压出来的目录
        un_list = q_res.get("data", {}).get("unarchive_result", {}).get("list", [])
        sub_dir_fid = next(
            (i["fid"] for i in un_list if p_task["main_name"] == i["file_name"]), None
        )
        if not sub_dir_fid:
            return

        if self.auto_clean:
            # 压缩包加入清理队列
            clean_list.append(p_task["zip_fid"])
            if self.auto_clean_zipdir:
                # 解压目录加入清理队列
                clean_list.append(sub_dir_fid)
            else:
                # 不自动清理时，解压目录重命名为压缩包名称占位
                account.rename(sub_dir_fid, p_task["zip_name"])
        else:
            # 不自动清理时，解压目录加入清理队列
            clean_list.append(sub_dir_fid)

        # 获取解压目录下的所有文件并应用重命名
        try:
            ls_res = account.ls_dir(sub_dir_fid)
            items = (((ls_res or {}).get("data") or {}).get("list")) or []
            for item in items:
                if item.get("dir"):
                    continue
                move_list.append(item["fid"])
                # 应用重命名规则
                if mr:
                    try:
                        file_name = str(item.get("file_name") or "").strip()
                        new_name = mr.sub(mr._resolved_pattern, mr._resolved_replace, file_name)
                        if new_name and new_name != file_name:
                            rename_ops.append((item["fid"], new_name))
                    except Exception:
                        pass
        except Exception as e:
            logger.warning("  ❌ 读取解压目录失败: %s", e)
