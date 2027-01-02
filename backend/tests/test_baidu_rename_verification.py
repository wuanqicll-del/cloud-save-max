import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from app.extensions.runtime.drama_executor.transfer import DramaPlanItem, DriveTransfer


def video(name, size=1000, directory=False):
    return dict(fid="/dest/" + name, file_name=name, size=size, dir=directory)


class RenameVerificationTest(unittest.TestCase):
    def setUp(self):
        self.drive = SimpleNamespace(DRIVE_TYPE="baidu", rename=Mock(return_value={"code": 0}))
        self.transfer = DriveTransfer(self.drive, None)
        self.old = video("raw.mkv")
        self.new = video("new.mkv")

    def rename(self, *listings):
        self.transfer.list_directory = Mock(side_effect=[
            {"data": {"list": rows}} if isinstance(rows, list) else rows for rows in listings
        ])
        self.transfer.rename_files(
            saved_fids=[self.old["fid"]], dest_root_fid="/dest",
            plan=[DramaPlanItem("source", None, "raw.mkv", "new.mkv", "", 1000)],
        )

    def test_moved_path(self):
        self.rename([self.new], [self.new])
        self.drive.rename.assert_called_once()

    def test_delayed_listing(self):
        self.rename([], [self.new])
        self.drive.rename.assert_called_once()

    def test_retry_only_if_unchanged(self):
        self.rename([self.old], [self.new])
        self.assertEqual(self.drive.rename.call_count, 2)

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
        self.rename([renamed], [renamed])
        self.drive.rename.assert_called_once()
