from __future__ import annotations

from heapq import nsmallest
from itertools import islice

from app.models.task import Task
from app.models.task_execution import TaskExecution


DRAMA_NOTIFY_TITLE = "【智能追剧平台】"


def aggregate_failure(taskname: str, stage: str, reason: str) -> str:
    return f"❌ 聚合追剧《{taskname}》执行异常\n失败阶段：{stage}\n失败原因：{reason or '未知错误'}"


def build_task_section(task: Task, execution: TaskExecution) -> tuple[str, bool]:
    if execution.status == 'aborted':
        return "", False
    lines = []
    if execution.status == 'failed' and not getattr(execution, '_aggregate_submitted', False):
        reason = str(execution.message or '').strip() or '未知错误'
        if getattr(execution, 'stage', None) == 'aggregate':
            lines.append(aggregate_failure(task.taskname, '转存', reason))
        else:
            lines.append(f'❌《{task.taskname}》执行失败：\n{reason}')
    if warning := getattr(execution, '_source_time_warning', None):
        lines.append(warning)
    suspects = getattr(execution, '_suspect_folders', None)
    if suspects:
        lines.append(f'⚠️《{task.taskname}》发现疑似假资源，已过滤 {len(suspects)} 个文件夹：')
        lines.extend(f'• {notice}' for notice in suspects)
    tv_skips = getattr(execution, '_tv_skips', None)
    if tv_skips:
        lines.append(f'⚠️《{task.taskname}》无法确定电视剧集号，已跳过以下文件（按文件名去重，共 {len(tv_skips)} 个）。请检查命名规则：')
        lines.extend('• ' + ' '.join(name.split())[:100] for name in nsmallest(5, tv_skips))
        if len(tv_skips) > 5:
            lines.append(f'另有 {len(tv_skips) - 5} 个未列出')
    skips = getattr(execution, '_tmdb_skips', None)
    if skips:
        title = 'TMDB 对照' if lines else f'⚠️《{task.taskname}》TMDB 对照'
        lines.append(f'{title}跳过 {sum(map(len, skips.values()))} 个文件：')
        for reason, names in islice(skips.items(), 5):
            sample = ' '.join(min(names).split())[:72]
            lines.append(f'• {reason}（{len(names)} 个）：{sample}')
        if len(skips) > 5:
            lines.append(f'另有 {len(skips) - 5} 类原因，详见执行日志')
    return '\n'.join(lines), bool(lines)
