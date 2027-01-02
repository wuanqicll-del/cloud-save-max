import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.extensions.runtime.drama_executor.transfer import DramaPlanItem, DriveTransfer


def video(name, size=1000, directory=False):
    return dict(fid="/dest/" + name, file_name=name, size=size, dir=directory)


class RenameVerificationTest(unittest.TestCase):
    def setUp(self):
        self.sleep = self.enterContext(patch('app.extensions.runtime.drama_executor.transfer.time.sleep'))
        self.drive = SimpleNamespace(DRIVE_TYPE="baidu", rename=Mock(return_value={"code": 0}))
        self.transfer = DriveTransfer(self.drive, None)
        self.old = video("raw.mkv")
        self.new = video("new.mkv")

    def rename(self, *listings):
        self.transfer.list_directory = Mock(side_effect=[
            {"data": {"list": rows}} if isinstance(rows, list) else rows for rows in listings
        ])
        return self.transfer.rename_files(
            saved_fids=[self.old["fid"]], dest_root_fid="/dest",
            plan=[DramaPlanItem("source", None, "raw.mkv", "new.mkv", "", 1000)],
        )

    def test_moved_path(self):
        self.assertEqual(self.rename([self.new]), ['/dest/new.mkv'])
        self.drive.rename.assert_called_once()
        self.sleep.assert_not_called()

    def test_delayed_listing(self):
        self.rename([], [self.new])
        self.drive.rename.assert_called_once()

    def test_stale_first_listing(self):
        self.assertEqual(self.rename([self.old], [self.new]), ['/dest/new.mkv'])
        self.drive.rename.assert_called_once()
        self.sleep.assert_called_once()

    def test_retry_only_if_unchanged(self):
        self.rename([self.old], [self.old], [self.new])
        self.assertEqual(self.drive.rename.call_count, 2)

    def test_sanitized_name_and_unchanged_file_keep_order(self):
        self.transfer.list_directory = Mock(return_value={'data': {'list': [self.new]}})
        paths = self.transfer.rename_files(
            saved_fids=['/dest/keep.mkv', '/dest/raw.mkv'], dest_root_fid='/dest',
            plan=[DramaPlanItem('1', None, 'keep.mkv', 'keep.mkv', '', 1),
                  DramaPlanItem('2', None, 'ra:w.mkv', 'new.mkv', '', 1000)],
        )
        self.assertEqual(paths, ['/dest/keep.mkv', '/dest/new.mkv'])
        self.drive.rename.assert_called_once_with('/dest/raw.mkv', 'new.mkv')

    def test_conflicts_and_ambiguous_results(self):
        for entries in ([self.old, self.new], [self.old, video("new.mkv", directory=True)],
                        [video("raw.mkv", 12)], [video("new.mkv", 12)], [video("new.mkv", directory=True)],
                        [dict(self.new, fid="/other/new.mkv")], OSError("offline")):
            with self.subTest(entries=entries):
                self.drive.rename.reset_mock()
                with self.assertRaises(RuntimeError):
                    self.rename(entries, entries)
                self.drive.rename.assert_called_once()

    def test_lost_response_requires_readback_before_retry(self):
        self.drive.rename.side_effect = TimeoutError("timeout")
        self.rename([self.new], [self.new])
        self.drive.rename.assert_called_once()

    def test_other_drive_keeps_stable_fid(self):
        self.drive.DRIVE_TYPE = "115"
        renamed = dict(self.new, fid=self.old["fid"])
        self.assertEqual(self.rename([renamed], [renamed]), [self.old['fid']])
        self.drive.rename.assert_called_once()
