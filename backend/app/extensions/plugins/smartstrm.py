import logging

from app.extensions.media.smartstrm import SmartStrmWebhook


logger = logging.getLogger(__name__)


class Smartstrm(SmartStrmWebhook):
    _logger = logger
    default_config = {
        "webhook": "",  # SmartStrm Webhook 地址
        "strmtask": "",  # SmartStrm 任务名，支持多个如 `tv,movie`
        "xlist_path_fix": "",  # 路径映射， SmartStrm 任务使用 quark 驱动时无须填写；使用 openlist 驱动时需填写 `/storage_mount_path:/quark_root_dir` ，例如把夸克根目录挂载在 OpenList 的 /quark 下，则填写 `/quark:/` ；以及 SmartStrm 会使 OpenList 强制刷新目录，无需再用 alist 插件刷新。
    }

    default_task_config = {
        "task_name": "",  # 任务名，支持多个如 `tv,movie`
        "storage_path": "",  # 存储路径，留空使用任务保存路径
        "incremental": False,  # 是否增量刷新
        "dir_time_check": False,  # 是否检查目录时间
        "keep_local_asset": True,  # 是否同步生成时保留本地刮削文件
        "delay": 0,  # 延迟时间，单位秒
    }
