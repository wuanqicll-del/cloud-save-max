import unittest
from unittest.mock import Mock

from app.extensions.adapters.baidu_adapter import BaiduAdapter


def folder(depth):
    return dict(fs_id=depth, path="/one" * depth, server_filename="one", isdir=1)


class ShareFolderTest(unittest.TestCase):
    def setUp(self):
        self.drive = BaiduAdapter.__new__(BaiduAdapter)
        self.drive._session = Mock()
        self.drive._api_access_shared = Mock(return_value={"errno": 0})
        self.drive._api_shared_paths = Mock(return_value=dict(shareid=1, uk=2, file_list=[folder(1)]))
        self.read = self.drive._api_list_shared_paths = Mock()

    def detail(self, fid):
        return self.drive.get_detail("sample", "sample:", fid, fetch_share_full_path=1)

    def test_seventh_level(self):
        def listing(path, uk, share_id, page=1):
            depth = path.count("/")
            if depth < 7:
                return {"list": [folder(depth + 1)]}
            return {"list": [dict(fs_id=100, isdir=0, server_filename="video.mkv")]}

        self.read.side_effect = listing
        result = self.detail("7")
        self.assertEqual(result["data"]["list"][0]["file_name"], "video.mkv")
        self.assertEqual([s["fid"] for s in result["data"]["full_path"]], list("1234567"))

    def test_missing_or_invalid_fid_never_uses_first_folder(self):
        self.read.return_value = {"list": []}
        for fid in ("999", "invalid"):
            with self.subTest(fid=fid):
                result = self.detail(fid)
                self.assertNotEqual(result["code"], 0)
                self.assertFalse(result["data"]["list"])
        self.read.assert_called_once()

    def test_cycles_are_bounded(self):
        self.read.return_value = {"list": [folder(1)]}
        result = self.detail("404")
        self.assertNotEqual(result["code"], 0)
        self.read.assert_called_once()

    def test_root_and_explicit_paths_are_preserved(self):
        self.assertEqual(self.detail("/")["data"]["list"][0]["fid"], "1")
        self.read.assert_not_called()
        self.read.return_value = {"list": []}
        self.assertEqual(self.detail("/one")["code"], 0)
        self.assertEqual(self.read.call_args.args[0], "/one")
