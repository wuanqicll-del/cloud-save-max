import unittest
from unittest.mock import Mock

from app.services.resource_search.providers import PanSouClient


class PanSouEmptyResultsTest(unittest.TestCase):
    def batches(self, *responses):
        client = PanSouClient("http://pansou")
        client.session = Mock()
        client.session.get.return_value.json.side_effect = responses
        cancel = Mock()
        cancel.wait.return_value = False
        return list(client.search_batches(
            "剧名", drive_type="baidu", cancelled=cancel, recheck_delay_seconds=8 if len(responses) > 1 else 0,
        ))

    def test_missing_group_allows_late_results(self):
        first = {"code": 0, "data": {"total": 0, "pending_sources": 1}}
        link = {"url": "https://pan.baidu.com/s/example"}
        second = {"code": 0, "data": {"total": 1, "merged_by_type": {"baidu": [link]}}}
        batches = self.batches(first, second)
        self.assertEqual([len(batch) for batch in batches], [0, 1])
        self.assertEqual(batches[1][0]["shareurl"], link["url"])

    def test_empty_batches_are_successful(self):
        first = {"code": 0, "data": {"total": 0, "pending_sources": 0}}
        second = {"code": 0, "data": {"total": 0, "merged_by_type": None}}
        self.assertEqual(self.batches(first, second), [[], []])
        sources = {"plugin": {"state": "succeeded"}, "tg": {"state": "failed"}}
        self.assertEqual(self.batches({"code": 0, "data": {"total": 0, "sources": sources}}), [[]])

    def test_errors_are_not_empty_batches(self):
        sources = {"plugin": {"state": "failed"}, "tg": {"state": "unreachable"}}
        for response in (
            {"code": 0, "data": {"total": 0, "sources": sources}},
            {"code": 0, "data": {"total": 0, "sources": sources, "merged_by_type": {}}},
            {"code": 0, "data": {"total": 0, "sources": sources, "merged_by_type": None}},
            {"code": 1, "data": {"total": 0}}, {"data": {"total": 0}},
            {"code": False, "data": {"total": 0}}, {"code": 0, "data": {}},
            {"code": 0, "data": {"total": 1}}, {"code": 0, "data": {"total": False}},
            {"code": 0, "data": {"total": "0"}}, {"code": 0, "data": {"total": 0.0}},
            {"code": 0, "data": {"total": 0, "merged_by_type": []}},
        ):
            with self.subTest(response=response):
                self.assertEqual(self.batches(response), [])
