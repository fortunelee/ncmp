from datetime import datetime
from typing import Dict, List

import requests

from ..utils.config import Config
from ..utils.logger import Logger
from .tasks.daily import DailyTask
from .tasks.extra import ExtraTask
from .tasks.recommend import RecommendTask


class MusicPartnerBot:
    def __init__(self, config: Config, logger: Logger, session: requests.Session):
        self.config = config
        self.logger = logger
        self.session = session
        self.api = {
            "user_info": "https://music.163.com/api/nuser/account/get",
        }
        self.last_result: Dict = {}

    def run(self) -> bool:
        try:
            nickname = self._verify_user()
            
            # 处理基础评分任务
            daily_task = DailyTask(self.session, self.logger, self.config)
            complete, task_data = daily_task._get_daily_tasks()
            daily_before = {
                "completed": task_data.get("completedCount", 0),
                "total": task_data.get("count", 0),
                "already_done": complete,
            }
            if not complete:
                daily_task._process_tasks(task_data)

            complete_after, task_data_after = daily_task._get_daily_tasks()
            
            # 处理额外评分任务
            extra_task = ExtraTask(self.session, self.logger, self.config)
            extra_summary = extra_task.process_extra_tasks(task_data["id"])

            extra_completed = extra_summary.get("completed_before", 0) + extra_summary.get("success_count", 0)

            recommend_task = RecommendTask(self.session, self.logger, self.config)
            recommend_summary = recommend_task.process()

            self.last_result = {
                "nickname": nickname,
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "daily": {
                    "before": daily_before,
                    "completed": task_data_after.get("completedCount", 0),
                    "total": task_data_after.get("count", 0),
                    "already_done": complete_after,
                    "scored_works": daily_task.scored_works,
                    "skipped_works": daily_task.skipped_works,
                },
                "extra": {
                    **extra_summary,
                    "completed": extra_completed,
                    "scored_works": extra_task.scored_works,
                    "failed_works": extra_task.failed_works,
                },
                "recommend": recommend_summary,
            }
            
            return True
            
        except Exception as e:
            self.logger.error(f"执行失败: {str(e)}")
            return False

    def format_result_email(self) -> str:
        """生成评分完成后的邮件正文"""
        result = self.last_result or {}
        daily = result.get("daily", {})
        extra = result.get("extra", {})

        lines = [
            "今日音乐合伙人任务已完成。",
            "",
            f"账号：{result.get('nickname', '未知')}",
            f"完成时间：{result.get('finished_at', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))}",
            "",
            f"基础任务：{daily.get('completed', 0)}/{daily.get('total', 0)}"
            + ("（今日此前已完成）" if daily.get("before", {}).get("already_done") else ""),
            f"额外任务：{extra.get('completed', 0)}/{extra.get('total_target', 0)}"
            + ("（今日此前已完成）" if extra.get("already_done") else ""),
        ]

        recommend = result.get("recommend", {})
        if recommend:
            finished = recommend.get("completed_before", 0) + recommend.get("success_count", 0)
            lines.append(
                f"推荐任务：{finished}/{recommend.get('target', 0)}"
                + ("（今日此前已完成）" if recommend.get("already_done") else "")
            )
            lines.append(
                f"推荐积分：{recommend.get('score_before', 0)} -> {recommend.get('score_after', 0)}"
            )

        scored_lines = self._format_work_lines("本次基础评分", daily.get("scored_works", []))
        extra_lines = self._format_work_lines("本次额外评分", extra.get("scored_works", []))
        if scored_lines:
            lines.extend(["", *scored_lines])
        elif daily.get("skipped_works"):
            skipped_lines = ["今日基础评分："]
            for work in daily.get("skipped_works", []):
                author = work.get("author") or "未知作者"
                score = work.get("score")
                score_text = f"：{score}分" if score else ""
                skipped_lines.append(f"- {work.get('name', '未知歌曲')}「{author}」{score_text}")
            lines.extend(["", *skipped_lines])
        if extra_lines:
            lines.extend(["", *extra_lines])

        recommend_lines = self._format_work_lines("本次推荐歌曲", recommend.get("recommended_works", []))
        if recommend_lines:
            lines.extend(["", *recommend_lines])

        failed_works = extra.get("failed_works") or []
        if failed_works:
            lines.extend(["", "额外任务失败歌曲：", *[f"- {name}" for name in failed_works]])

        failed_recommends = recommend.get("failed_works") or []
        if failed_recommends:
            lines.extend(["", "推荐失败歌曲：", *[f"- {name}" for name in failed_recommends]])

        return "\n".join(lines)

    @staticmethod
    def _format_work_lines(title: str, works: List[Dict]) -> List[str]:
        if not works:
            return []
        lines = [f"{title}（{len(works)} 首）："]
        for work in works:
            author = work.get("author") or "未知作者"
            lines.append(f"- {work.get('name', '未知歌曲')}「{author}」")
        return lines

    def _verify_user(self) -> str:
        """验证用户信息"""
        try:
            self.logger.info("开始验证用户信息...")
            response = self.session.get(url=self.api["user_info"]).json()
            
            profile = response.get("profile")
            if profile:
                nickname = profile["nickname"]
                self.logger.info(f'用户名: {nickname}')
                return nickname
            else:
                raise RuntimeError("获取用户信息失败")
                
        except Exception as e:
            raise RuntimeError(f"验证用户信息失败: {str(e)}") 