import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.services.resource_search import suggestions


class PanSouPendingCacheTest(unittest.TestCase):
    def setUp(self):
        suggestions.cache_clear()
        self.addCleanup(suggestions.cache_clear)
        self.db = Mock()
        self.db.scalars.return_value = ["baidu"]
        self.sources = {
            "pansou": SimpleNamespace(enabled=True, config_json='{"server":"http://pansou"}'),
            "cloudsaver": SimpleNamespace(enabled=False, config_json="{}"),
        }
        self.enterContext(patch.object(suggestions, "ensure_default_sources", return_value=self.sources))
        self.enterContext(patch.object(suggestions, "preview_cache_ttl", return_value=300))
        self.enterContext(patch.object(suggestions._SearchFlight, "wait", return_value=False))
        self.get = self.enterContext(patch("requests.Session.get"))

    def search(self):
        rows, _, message = suggestions.fetch_task_suggestions(
            self.db, "剧名", deep=1, drive_type="baidu", filter_invalid=False, stats={})
        self.assertIsNone(message)
        return [row["shareurl"] for row in rows]

    def test_case_and_whitespace_share_one_query_and_cache_entry(self):
        self.sources['pansou'].config_json = '{"server":"http://pansou","recheck_delay_seconds":0}'
        self.sources['cloudsaver'] = SimpleNamespace(
            enabled=True, config_json='{"server":"http://cloudsaver","username":"mock","password":"mock"}')
        self.get.return_value.json.return_value = {'code': 0, 'data': {'total': 0}}
        with patch.object(suggestions.CloudSaverClient, 'auto_login_search',
                          return_value={'success': True, 'data': []}) as search:
            for name in ('  奔 跑　吧 TV (2026) ', '奔跑吧tv(2026)'):
                suggestions.fetch_task_suggestions(self.db, name, deep=1, drive_type='baidu', filter_invalid=False)
            search.assert_called_once_with('奔跑吧tv(2026)')
            self.get.assert_called_once()
            self.assertEqual(self.get.call_args.kwargs['params']['kw'], '奔跑吧tv(2026)')

    def test_pending_recheck_keeps_results_but_allows_another_search(self):
        link = {"url": "https://pan.baidu.com/s/first", "note": "剧名"}
        late = {"url": "https://pan.baidu.com/s/late", "note": "剧名"}
        pending = {"code": 0, "data": {"pending_sources": 1, "merged_by_type": {"baidu": [link]}}}
        done = {"code": 0, "data": {"pending_sources": 0, "merged_by_type": {"baidu": [link, late]}}}
        self.get.return_value.json.side_effect = [pending, pending, pending, done]
        self.assertEqual(self.search(), [link["url"]])
        self.assertEqual(self.search(), [link["url"], late["url"]])
        self.assertEqual(self.search(), [link["url"], late["url"]])
        self.assertEqual(self.get.call_count, 4)

    def test_all_failed_recheck_is_not_cached(self):
        pending = {'code': 0, 'data': {'total': 0, 'pending_sources': 1}}
        failed = {'code': 0, 'data': {'total': 0, 'merged_by_type': {},
                                      'sources': {'tg': {'state': 'failed'}, 'plugin': {'state': 'timed_out'}}}}
        done = {'code': 0, 'data': {'total': 0, 'pending_sources': 0}}
        self.get.return_value.json.side_effect = [pending, failed, pending, done]
        rows, _, warning = suggestions.fetch_task_suggestions(
            self.db, '剧名', deep=1, drive_type='baidu', filter_invalid=False, stats={})
        self.assertEqual(rows, [])
        self.assertIn('失败', warning)
        self.assertEqual(self.search(), [])
        self.assertEqual(self.search(), [])
        self.assertEqual(self.get.call_count, 4)

    def test_no_recheck_uses_the_only_batch_and_accepts_legacy_responses(self):
        self.sources["pansou"].config_json = '{"server":"http://pansou","recheck_delay_seconds":0}'
        pending = {"code": 0, "data": {"pending_sources": 1, "merged_by_type": {}}}
        legacy = {"code": 0, "data": {"merged_by_type": {}}}
        self.get.return_value.json.side_effect = [pending, legacy]
        for expected in (1, 2, 2):
            self.assertEqual(self.search(), [])
            self.assertEqual(self.get.call_count, expected)
