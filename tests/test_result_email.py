import os
import sys
import unittest
from types import SimpleNamespace

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.core.bot import MusicPartnerBot


class ResultEmailTest(unittest.TestCase):
    def test_format_result_email_includes_score_summary(self):
        bot = MusicPartnerBot(SimpleNamespace(), SimpleNamespace(), SimpleNamespace())
        bot.last_result = {
            "nickname": "测试用户",
            "finished_at": "2026-12-21 01:10:00",
            "daily": {
                "before": {"already_done": False},
                "completed": 5,
                "total": 5,
                "scored_works": [{"name": "歌曲A", "author": "作者A"}],
                "skipped_works": [],
            },
            "extra": {
                "completed": 7,
                "total_target": 7,
                "already_done": False,
                "scored_works": [{"name": "歌曲B", "author": "作者B"}],
                "failed_works": [],
            },
            "recommend": {
                "target": 3,
                "completed_before": 0,
                "success_count": 3,
                "score_before": 0,
                "score_after": 9,
                "already_done": False,
                "recommended_works": [{"name": "歌曲C", "author": "作者C"}],
                "failed_works": [],
            },
        }

        content = bot.format_result_email()

        self.assertIn("今日音乐合伙人任务已完成。", content)
        self.assertIn("账号：测试用户", content)
        self.assertIn("基础任务：5/5", content)
        self.assertIn("额外任务：7/7", content)
        self.assertIn("推荐任务：3/3", content)
        self.assertIn("歌曲A「作者A」", content)
        self.assertIn("歌曲B「作者B」", content)
        self.assertIn("歌曲C「作者C」", content)


if __name__ == "__main__":
    unittest.main()
