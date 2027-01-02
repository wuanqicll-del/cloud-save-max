import unittest
from unittest.mock import Mock, patch

from app.extensions.adapters.baidu_adapter import BaiduAdapter
from app.extensions.runtime.drama_executor.transfer import DramaPlanItem, DriveTransfer


class TransferResultTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("app.extensions.adapters.baidu_adapter.time.sleep"))

    def drive(self, payload, names=("b.mkv", "a.mkv")):
        drive = BaiduAdapter.__new__(BaiduAdapter)
        drive._session = Mock()
        drive._open_share = Mock(return_value=(0, {"uk": 1, "shareid": 2}))
        drive._request = Mock(return_value=Mock(status_code=200))
        drive._request.return_value.json.return_value = payload
        files = [{"fid": "/dest/" + name, "file_name": name} for name in names]
        drive.ls_dir = Mock(side_effect=[
            {"code": 0, "data": {"list": []}},
            {"code": 0, "data": {"list": files}},
        ])
        return drive

    def save_batch(self, drive):
        plan = [DramaPlanItem(i, i, name, name, "") for i, name in (("1", "a.mkv"), ("2", "b.mkv"))]
        return DriveTransfer(drive, None).save_files(pwd_id="s", stoken="s:", dest_root_fid="/dest", plan=plan)

    def test_batch_success_keeps_source_order(self):
        drive = self.drive({"errno": "0", "info": [{"errno": "0"}, {"error_code": "0"}]})
        self.assertEqual(self.save_batch(drive), ["/dest/a.mkv", "/dest/b.mkv"])
        drive._request.assert_called_once()

    def test_explicit_errors_override_visible_files(self):
        for payload, code, reasons in (
            ({"errno": -65, "errmsg": "请求详情"}, -65, ("限流",)),
            ({"error_code": -65}, -65, ("限流",)),
            ({"errno": "0", "error_code": "-65"}, -65, ("限流",)),
            ({"error_code": "请求详情"}, 1, ("解析失败",)),
            ({"errno": 0, "info": [{"errno": 0}, {"errno": -9}]}, -9, ("文件不存在",)),
            ({"info": [{}, {"error_code": "12345", "error_msg": "请求详情"}]}, 12345, ("12345",)),
            ({"errno": 12, "info": [{"errno": -9}, {"error_code": -65}]}, 12, ("文件不存在", "限流")),
        ):
            with self.subTest(payload=payload):
                drive = self.drive(payload)
                result = drive.save_file(["1", "2"], ["1", "2"], "/dest", "s", "s:", ["a.mkv", "b.mkv"])
                self.assertEqual(result["code"], code)
                for reason in reasons:
                    self.assertIn(reason, result["message"])
                self.assertNotIn("请求详情", result["message"])
                self.assertEqual(result["data"], {})
                drive.ls_dir.assert_called_once_with("/dest")
                drive._request.assert_called_once()

    def test_partial_batch_stops_without_replaying(self):
        for payload, reason in (
            ({"errno": 0, "info": [{"errno": 0}, {"errno": -9}]}, "文件不存在"),
            ({"errno": 0}, "未完整确认"),
        ):
            with self.subTest(payload=payload):
                drive = self.drive(payload, ("a.mkv",))
                with self.assertRaisesRegex(RuntimeError, reason):
                    self.save_batch(drive)
                drive._request.assert_called_once()
