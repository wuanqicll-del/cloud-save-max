import unittest
from unittest.mock import Mock, patch

from app.core.errors import ApiError
from app.extensions.adapters.baidu_adapter import BaiduAdapter
from app.schemas.task_browse import SharePreviewIn
from app.services.shares import preview


def item(n):
    return dict(fs_id=n, server_filename=f"{n}.mkv", path=f"/dest/{n}.mkv", isdir=0)


class DirectoryPagesTest(unittest.TestCase):
    def setUp(self):
        self.drive = BaiduAdapter.__new__(BaiduAdapter)
        self.drive._session = Mock()
        self.drive._api_access_shared = Mock(return_value={"errno": 0})
        self.drive._api_shared_paths = Mock(return_value=dict(
            shareid=1, uk=10, file_list=[dict(item(999), path="/dest", isdir=1)]))
        self.pages = self.drive._api_list_shared_paths = Mock()

    def detail(self):
        return self.drive.get_detail("sample", "sample:", "/dest")

    def test_personal_directory(self):
        request = self.drive._request = Mock(side_effect=[
            Mock(json=lambda: {"list": [item(n) for n in range(1, 201)]}),
            Mock(json=lambda: {"list": [item(201)]}),
        ])
        result = self.drive.ls_dir("/dest")
        self.assertEqual(len(result["data"]["list"]), 201)
        self.assertEqual([c.kwargs["params"]["page"] for c in request.call_args_list], ["1", "2"])

    def test_share_and_directory_lookup(self):
        first = {"list": [item(i) for i in range(1, 101)]}
        self.pages.side_effect = [first, {"list": [item(101)]}]
        self.assertEqual(len(self.detail()["data"]["list"]), 101)
        self.pages.side_effect = [first, {"list": [dict(item(102), isdir=1, path="/dest/more")]},
                                  {"list": [item(103)]}]
        result = self.drive.get_detail("sample", "sample:", "102")
        self.assertEqual([f["fid"] for f in result["data"]["list"]], ["103"])

    def test_empty_full_and_explicit_end(self):
        rows = [item(i) for i in range(1, 101)]
        for replies in ([{"list": []}], [{"list": rows, "has_more": 0}], [{"list": rows}, {"list": []}]):
            self.pages.reset_mock()
            self.pages.side_effect = replies
            result = self.detail()
            self.assertEqual(result["code"], 0)
            self.assertEqual(len(result["data"]["list"]), len(replies[0]["list"]))
            self.assertEqual(self.pages.call_count, len(replies))

    def test_do_not_report_partial_results(self):
        for tail in ({"has_more": 1}, {"list": []}, {"list": [item(1)]}, {"errno": -65},
                     {"list": [item(2)], "total": 3, "has_more": False}):
            with self.subTest(tail=tail):
                self.pages.side_effect = [{"list": [item(1)], "has_more": 1}, tail]
                result = self.detail()
                self.assertNotEqual(result["code"], 0)
                self.assertFalse(result["data"]["list"])

    def test_preview_reports_incomplete_directory(self):
        self.pages.side_effect = [{"list": [item(1)], "has_more": True}, {}]
        payload = SharePreviewIn(shareurl="https://pan.baidu.com/s/1offline", pdir_fid="/dest")
        with patch.object(preview, "DatabaseAccountManager") as accounts, \
                patch.object(preview, "pick_default_account_name", return_value="mock"), \
                patch.object(preview, "get_or_create_tmdb_setting"):
            accounts.return_value.get_adapter_for_task.return_value = self.drive
            with self.assertRaises(ApiError) as context:
                preview.preview_share(payload, None)
            self.assertEqual(context.exception.code, "TASK_SHARE_LIST_FAILED")
