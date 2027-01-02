import unittest
from unittest.mock import Mock, patch

from app.extensions.adapters.baidu_adapter import BaiduAdapter


class TransferPrecheckTest(unittest.TestCase):
    def setUp(self):
        self.drive = BaiduAdapter.__new__(BaiduAdapter)
        self.drive._session = Mock()
        self.drive._api_access_shared = Mock(return_value={"errno": 0})
        self.drive._api_shared_paths = Mock(return_value={"shareid": 1, "uk": 2, "file_list": [{"fs_id": 2}]})
        self.drive._api_transfer_shared_paths = Mock(return_value={"errno": 0})
        self.drive.ls_dir = Mock(return_value={"code": 0, "data": {"list": []}})
        sleep = patch("app.extensions.adapters.baidu_adapter.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def save(self, password=""):
        return self.drive.save_file(["2"], ["2"], "/dest", "s", "s:" + password, ["demo.mkv"])

    def test_missing_password_requires_readable_public_files(self):
        self.drive._api_access_shared.return_value = {"errno": 4}
        for data in ({}, {"shareid": 1, "uk": 2, "file_list": []}, {"errno": 429}):
            self.drive._api_shared_paths.return_value = data
            self.assertNotEqual(self.drive.get_stoken('s')['code'], 0)
            self.assertNotEqual(self.save()['code'], 0)
        self.drive._api_transfer_shared_paths.assert_not_called()

    def test_missing_target_never_falls_back_to_root(self):
        self.drive._resolve_fid_to_path = Mock(return_value='/')
        self.assertNotEqual(self.save()['code'], 0)
        self.drive.ls_dir.assert_not_called()
        self.drive._api_transfer_shared_paths.assert_not_called()

    def test_unreadable_destination(self):
        for before in ({"code": 1}, {"code": 0, "data": {}},
                       {"code": 0, "data": {"list": [{"fid": ""}]}}, OSError("offline")):
            with self.subTest(before=before):
                self.drive.ls_dir.side_effect = [before]
                result = self.save()
                self.drive._api_transfer_shared_paths.assert_not_called()
                self.assertNotEqual(result["code"], 0)

    def test_rejected_share_never_transfers(self):
        for response in ({"errno": -62}, {"error_code": -65}, {"errno": 4}, {}, {"errno": 429}):
            with self.subTest(response=response):
                self.drive._api_access_shared.return_value = response
                self.assertNotEqual(self.drive.get_stoken("s", "bad")["code"], 0)
                self.assertNotEqual(self.drive.get_detail("s", "s:bad", "/")["code"], 0)
                self.assertNotEqual(self.save("bad")["code"], 0)
                self.drive._api_shared_paths.assert_not_called()
                self.drive._api_transfer_shared_paths.assert_not_called()

    def test_rate_limited_without_json(self):
        del self.drive._api_access_shared
        self.drive._shared_init_url = Mock(return_value="https://example.invalid/?surl=s")
        response = Mock(status_code=429)
        response.json.side_effect = ValueError("not JSON")
        self.drive._request = Mock(return_value=response)
        self.assertEqual(self.drive.get_stoken("s")["code"], 429)
        response.json.assert_not_called()
        self.drive._request.assert_called_once()

    def test_missing_share_metadata(self):
        self.drive._api_shared_paths.return_value = {"errno": -9}
        self.assertNotEqual(self.save()["code"], 0)
        self.drive._api_transfer_shared_paths.assert_not_called()

    def test_normal_and_public_shares(self):
        after = {"code": 0, "data": {"list": [{"fid": "/dest/demo.mkv", "file_name": "demo.mkv"}]}}
        for errno, password in ((0, "ok"), (4, "")):
            with self.subTest(errno=errno):
                self.drive._api_access_shared.return_value = {"errno": errno}
                self.drive.ls_dir.side_effect = [{"code": 0, "data": {"list": []}}, after]
                self.assertEqual(self.drive.get_stoken("s", password)["code"], 0)
                self.assertEqual(self.save(password)["data"]["save_as_top_fids"], ["/dest/demo.mkv"])
        self.assertEqual(self.drive._api_transfer_shared_paths.call_count, 2)
