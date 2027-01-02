import unittest
from unittest.mock import Mock

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.telegram_bot_session import TelegramBotSession
from app.services.telegram_bot.search import dispatch_search_results, dispatch_tmdb_results, handle_keyword, run_search_resources
from app.services.telegram_bot.session_store import load_session_data, save_session_data


class TelegramSearchErrorsTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        TelegramBotSession.__table__.create(engine)
        self.db = self.enterContext(Session(engine))
        self.bot = Mock()
        self.bot.config.user_id = 1
        self.bot._edit_or_send.return_value = 2

    def search(self, message, items=None):
        self.bot._actions.return_value.search_resources.return_value = {"items": items or [], "message": message}
        run_search_resources(self.bot, self.db, 1, keyword="剧名",
                             replace_task_id=None, message_id=2)
        return self.bot._edit_or_send.call_args.args[1]

    def test_replacement_uses_task_name_after_tmdb_selection(self):
        name = '奔跑吧(2026)'
        actions = self.bot._actions.return_value
        actions.extract_share_candidates.return_value = []
        actions.search_resources.return_value = {'items': []}
        actions.search_tmdb_media.return_value = {'configured': True, 'items': [
            {'id': 42, 'media_type': 'tv', 'display_title': '奔跑吧·特别篇'}]}
        for bound in (True, False):
            with self.subTest(bound=bound):
                context = {'taskname': name, 'replace_task_id': 1}
                if bound:
                    context.update(tmdb_id=42, tmdb_media_type='tv')
                save_session_data(self.db, chat_id=1, user_id=1, scene='search', step='await_keyword', context=context)
                self.db.commit()
                handle_keyword(self.bot, self.db, 1, '搜索', load_session_data(self.db, chat_id=1, user_id=1))
                if not bound:
                    dispatch_tmdb_results(self.bot, self.db, 1, 2, ['pick', '0'])
                actions.search_resources.assert_called_once_with(name)
                actions.search_resources.reset_mock()

    def test_source_error_is_distinct_from_no_matches(self):
        error = "搜索源请求失败，请稍后重试"
        failed = self.search(error)
        self.assertIn(error, failed)
        self.assertNotIn("暂无结果", failed)
        dispatch_search_results(self.bot, self.db, 1, 2, ["list", "1"])
        self.assertEqual(self.bot._edit_or_send.call_args.args[1], failed)
        empty = self.search(None)
        self.assertIn("暂无结果", empty)
        self.assertNotIn(error, empty)

    def test_successful_results_are_unchanged(self):
        text = self.search("链接校验完成", [{"taskname": "第一季"}])
        self.assertIn("第一季", text)
        self.assertNotIn("链接校验完成", text)
