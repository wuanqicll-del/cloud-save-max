import unittest
from unittest.mock import Mock

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.telegram_bot_session import TelegramBotSession
from app.services.telegram_bot.search import dispatch_search_results, run_search_resources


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
        run_search_resources(self.bot, self.db, 1, input_keyword="剧名", resource_keyword="剧名",
                             replace_task_id=None, message_id=2)
        return self.bot._edit_or_send.call_args.args[1]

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
