import unittest
from unittest.mock import Mock, patch

from requests import Response
from requests.exceptions import ConnectionError

from app.core.errors import ApiError
from app.extensions.adapters.baidu_adapter import BaiduAdapter
from app.extensions.runtime.drama_executor.transfer import DriveTransfer
from app.schemas.task_browse import DriveBrowseIn
from app.services.drives import browse


def response(status=200, **body):
    reply = Response()
    reply.status_code = status
    reply.url = "https://example.invalid/api/list?dir=private"
    reply.json = lambda: body
    return reply


class DirectoryReadErrorsTest(unittest.TestCase):
    def setUp(self):
        self.drive = BaiduAdapter()
        self.drive._session = Mock()
        self.drive._request = Mock()
        self.drive._api_makedir = Mock(return_value={"errno": 0})
        self.transfer = DriveTransfer(self.drive, None)

    def browse(self, path):
        with patch.object(browse, "resolve_account", return_value=("offline", "baidu")), \
                patch.object(browse, "drive_adapter", return_value=self.drive):
            return browse.browse_drive(DriveBrowseIn(dir_path=path), None)

    def test_unreadable_parent_never_triggers_mkdir(self):
        for replies in ([response(429)], [response(503, list=[])], [response(list=[], total=2)], [response(errno=-6)],
                        [response(list=[{"path": "/other"}], has_more=1), response(errno=-9)]):
            with self.subTest(replies=replies):
                self.drive._request.side_effect = replies
                self.drive._api_makedir.reset_mock()
                with self.assertRaises(RuntimeError):
                    self.transfer.ensure_directory("/new/dest")
                self.drive._api_makedir.assert_not_called()

    def test_browse_reports_lookup_and_listing_errors(self):
        offline = ConnectionError("GET https://example.invalid/api/list?dir=private")
        for path in ("/", "/dest"):
            for reply, reason in ((response(429), "限流"), (response(list=[], total=2), "分页"),
                                  (response(503, list=[]), "读取失败"), (offline, "读取失败")):
                with self.subTest(path=path, reply=reply):
                    self.drive._request.side_effect = [reply]
                    with self.assertRaises(ApiError) as error:
                        self.browse(path)
                    self.assertEqual(error.exception.http_status, 400)
                    self.assertEqual(error.exception.code, "DRIVE_LIST_FAILED")
                    self.assertIn(reason, error.exception.message)
                    self.assertNotIn("example.invalid", error.exception.message)

    def test_missing_directory_is_created_and_verified(self):
        for path, lookup in (("/dest", response(list=[])), ("/new/dest", response(errno=-9)),
                             ("/new/dest", response(error_code=31066))):
            with self.subTest(path=path):
                self.drive._request.side_effect = [lookup, response(list=[{"path": path, "isdir": 1}])]
                self.drive._api_makedir.reset_mock()
                self.assertEqual(self.transfer.ensure_directory(path), path)
                self.drive._api_makedir.assert_called_once_with(path)

    def test_empty_existing_and_missing_directories(self):
        self.drive._request.return_value = response(list=[])
        root = self.browse("/")
        self.assertTrue(root.exists)
        self.assertEqual(root.items, [])
        self.assertFalse(self.browse("/dest").exists)
        self.drive._request.return_value = response(list=[{"path": "/dest", "isdir": 1}])
        self.assertEqual(self.transfer.ensure_directory("/dest"), "/dest")
        self.drive._api_makedir.assert_not_called()
