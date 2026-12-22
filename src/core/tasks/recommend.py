import hashlib
import json
import time
import uuid
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse, urlunparse

from src.core.client import EncryptedClient


DEFAULT_NOTE_TEMPLATE = "今日推荐：{artist} 的《{name}》。旋律很耐听，分享给大家。"
DEFAULT_COMMENT_TEMPLATE = "在这里遇见 {artist} 的《{name}》，值得一听。"
DEFAULT_TOPIC = {
    "id": "13827903",
    "name": "音乐合伙人的乐迷团",
    "type": 3,
    "subType": 11,
    "selected": True,
}


class RecommendTask:
    def __init__(self, session, logger, config):
        self.session = session
        self.logger = logger
        self.config = config
        self.client = EncryptedClient(session)
        self.api = {
            "task_data": "https://interface.music.163.com/api/music/partner/daily/task/get",
            "task_data_weapi": "https://interface.music.163.com/weapi/music/partner/daily/task/get",
            "rcmd_list": "https://interface.music.163.com/weapi/music/partner/rcmd/resource/list",
            "report": "https://interface.music.163.com/weapi/partner/resource/interact/report",
            "nos_token": "https://music.163.com/weapi/nos/token/alloc",
            "nos_token_eapi": "https://music.163.com/eapi/nos/token/alloc",
            "event_img": "https://music.163.com/api/upload/event/img/v1",
            "event_img_eapi": "https://music.163.com/eapi/upload/event/img/v1",
            "share": "https://interface3.music.163.com/eapi/note/share/friends/resource",
            "share_weapi": "https://music.163.com/weapi/note/share/friends/resource",
            "comment": "https://interface3.music.163.com/eapi/v1/resource/comments/add",
            "comment_weapi": "https://music.163.com/weapi/v1/resource/comments/add",
            "user_info": "https://music.163.com/api/nuser/account/get",
        }
        self.recommended_works = []
        self.failed_works = []

    def process(self) -> Dict:
        target = int(self.config.get("recommend_count", 3) or 0)
        summary = {
            "target": target,
            "completed_before": 0,
            "success_count": 0,
            "score_before": 0,
            "score_after": 0,
            "already_done": False,
            "recommended_works": self.recommended_works,
            "failed_works": self.failed_works,
        }
        if target <= 0:
            self.logger.info("推荐任务已关闭")
            return summary

        daily = self._get_daily_data()
        items = self._collect_candidates(daily)
        completed = [item for item in items if self._is_completed(item)]
        summary["completed_before"] = len(completed)
        summary["score_before"] = int(daily.get("curRcmdScore") or 0)

        if len(completed) >= target or summary["score_before"] >= target * 3:
            self.logger.info(f"今日推荐任务已完成[{min(len(completed), target)}/{target}]")
            summary["already_done"] = True
            summary["score_after"] = summary["score_before"]
            return summary

        pending = [item for item in items if not self._is_completed(item) and item.get("canInteract", True)]
        need = target - len(completed)
        self.logger.info(f"发现 {len(pending)} 首待推荐歌曲，今日还需完成 {need} 首")

        for item in pending:
            if summary["success_count"] >= need:
                break
            work = item.get("work") or {}
            try:
                self._recommend_one(item)
                summary["success_count"] += 1
                self.recommended_works.append({
                    "name": work.get("name", "未知歌曲"),
                    "author": work.get("authorName", ""),
                })
                self.logger.info(
                    f"成功完成第 {summary['success_count']}/{need} 首推荐："
                    f"{work.get('name')}「{work.get('authorName', '')}」"
                )
            except Exception as e:
                name = work.get("name", "未知歌曲")
                self.failed_works.append(name)
                self.logger.warning(f"推荐歌曲 {name} 失败，尝试下一首: {e}")

        after = self._get_daily_data()
        summary["score_after"] = int(after.get("curRcmdScore") or 0)
        summary["recommended_works"] = self.recommended_works
        summary["failed_works"] = self.failed_works

        finished = summary["completed_before"] + summary["success_count"]
        if finished < target:
            raise RuntimeError(f"推荐任务未完成：{finished}/{target}")
        return summary

    def _get_daily_data(self) -> Dict:
        data = {}
        try:
            response = self.client.weapi_post(
                self.api["task_data_weapi"],
                {},
                headers={"Referer": "https://mp.music.163.com/"},
            )
            if response.get("code") == 200:
                data = response.get("data") or {}
        except Exception as e:
            self.logger.warning(f"加密读取推荐任务状态失败，改用普通接口: {e}")

        if not data:
            response = self.session.get(url=self.api["task_data"]).json()
            if response.get("code") != 200:
                raise RuntimeError(f"获取推荐任务状态失败: {response.get('message', '未知错误')}")
            data = response.get("data") or {}
        return data

    def _collect_candidates(self, daily: Dict) -> List[Dict]:
        items = list(daily.get("recResources") or [])
        try:
            response = self.client.weapi_post(
                self.api["rcmd_list"],
                {"page": json.dumps({"size": 100, "cursor": ""}, separators=(",", ":"))},
                headers={"Referer": "https://mp.music.163.com/"},
            )
            if response.get("code") == 200:
                resources = ((response.get("data") or {}).get("resources")) or []
                if resources:
                    items = self._merge_items(resources, items)
        except Exception as e:
            self.logger.warning(f"推荐列表读取失败，改用每日任务中的推荐歌曲: {e}")
        return items

    @staticmethod
    def _merge_items(primary: List[Dict], fallback: List[Dict]) -> List[Dict]:
        merged = []
        index = {}
        for item in list(primary) + list(fallback):
            work = item.get("work") or {}
            work_id = work.get("id")
            if not work_id:
                continue
            if work_id in index:
                current = merged[index[work_id]]
                current["publishEvent"] = bool(current.get("publishEvent") or item.get("publishEvent"))
                current["publishComment"] = bool(current.get("publishComment") or item.get("publishComment"))
                current["canInteract"] = bool(current.get("canInteract", True) and item.get("canInteract", True))
            else:
                index[work_id] = len(merged)
                merged.append(dict(item))
        return merged

    @staticmethod
    def _is_completed(item: Dict) -> bool:
        return bool(item.get("publishEvent") and item.get("publishComment"))

    def _recommend_one(self, item: Dict) -> None:
        work = item["work"]
        if not item.get("listened"):
            self._prepare_listen(work)
        if not item.get("publishEvent"):
            event_id = self._publish_note(item)
            self._report(work, "PUBLISH_EVENT", event_id)
        if not item.get("publishComment"):
            comment_id = self._publish_comment(work)
            self._report(work, "PUBLISH_COMMENT", comment_id)

    def _prepare_listen(self, work: Dict) -> None:
        play_url = work.get("playUrl")
        if play_url:
            try:
                self.session.get(play_url, timeout=20)
            except Exception as e:
                self.logger.warning(f"获取推荐音频失败，继续尝试上报试听: {e}")
        delay = max(float(self.config.get_wait_time()), 16)
        self.logger.info(f"等待 {delay:.1f} 秒后上报试听...")
        time.sleep(delay)
        self._report(work, "PLAY_END", None)

    def _publish_note(self, item: Dict) -> int:
        work = item["work"]
        pics = self._upload_cover(work.get("coverUrl") or "")
        title = f"推荐《{work.get('name', '今日歌曲')}》"[:100]
        content = self._render_template(
            self.config.get("recommend_note") or DEFAULT_NOTE_TEMPLATE,
            work,
        )
        topics = self._build_topics(item)
        payload = {
            "id": str(work["resourceId"]),
            "uid": str(self._user_id()),
            "title": title,
            "msg": content,
            "type": "song",
            "pics": pics,
            "uuid": uuid.uuid4().hex,
            "privacySetting": "0",
            "socialSpaceVisible": 1,
            "activityInfoList": json.dumps(topics, ensure_ascii=False),
            "pubSource": json.dumps({
                "bizCode": "Music_Partner",
                "entranceCode": "Publisher_Redirect",
                "needReachNotice": True,
                "tagDto": None,
            }, ensure_ascii=False),
            "autoSaveDraft": True,
            "useNewUpload": True,
            "fromRN": True,
        }
        response = self._publish_with_fallback(
            eapi_url=self.api["share"],
            eapi_path="/api/note/share/friends/resource",
            weapi_url=self.api["share_weapi"],
            payload=payload,
        )
        if response.get("needPolling"):
            time.sleep(3)
        event_id = self._extract_event_id(response)
        if response.get("code") != 200 or event_id <= 0:
            raise RuntimeError(f"发布推荐笔记失败: {response.get('message') or response.get('msg') or response}")
        self.logger.info(f"推荐笔记已发布，ID={event_id}")
        return event_id

    def _publish_comment(self, work: Dict) -> int:
        content = self._render_template(
            self.config.get("recommend_comment") or DEFAULT_COMMENT_TEMPLATE,
            work,
        )
        payload = {
            "threadId": f"R_SO_4_{work['resourceId']}",
            "content": content,
            "resourceType": "0",
            "source": '{"type":16}',
        }
        response = self._publish_with_fallback(
            eapi_url=self.api["comment"],
            eapi_path="/api/v1/resource/comments/add",
            weapi_url=self.api["comment_weapi"],
            payload=payload,
        )
        comment_id = (
            ((response.get("comment") or {}).get("commentId"))
            or response.get("commentId")
            or response.get("id")
            or 0
        )
        if response.get("code") != 200 or int(comment_id) <= 0:
            raise RuntimeError(f"发布推荐乐评失败: {response.get('message') or response.get('msg') or response}")
        self.logger.info(f"推荐乐评已发布，ID={comment_id}")
        return int(comment_id)

    def _upload_cover(self, cover_url: str) -> str:
        if not cover_url:
            raise RuntimeError("推荐歌曲缺少封面")
        image_bytes, ext, content_type = self._download_cover(cover_url)
        token_payload = {
            "bucket": "yyimgs",
            "ext": ext,
            "filename": f"cover.{ext}",
            "local": False,
            "nos_product": 0,
            "return_body": '{"code":200,"size":"$(ObjectSize)"}',
            "type": "image",
            "fileSize": len(image_bytes),
            "md5": hashlib.md5(image_bytes).hexdigest(),
        }
        token_resp = {}
        try:
            token_resp = self.client.weapi_post(self.api["nos_token"], token_payload)
        except Exception as e:
            self.logger.warning(f"网页封面凭证获取失败，改用加密接口: {e}")
        result = token_resp.get("result") or {}
        if token_resp.get("code") != 200 or not result.get("token") or not result.get("objectKey"):
            token_resp = self.client.eapi_post(
                self.api["nos_token_eapi"],
                "/api/nos/token/alloc",
                {
                    "filename": f"cover.{ext}",
                    "local": "false",
                    "nos_product": 0,
                    "fileSize": len(image_bytes),
                    "md5": hashlib.md5(image_bytes).hexdigest(),
                    "ext": ext,
                    "type": "image",
                },
            )
            result = token_resp.get("result") or {}
        if token_resp.get("code") != 200 or not result.get("token") or not result.get("objectKey"):
            raise RuntimeError(f"获取封面上传凭证失败: {token_resp}")

        upload_url = (
            f"https://nosup-hz1.127.net/{result.get('bucket') or 'yyimgs'}/"
            f"{result['objectKey']}?offset=0&complete=true&version=1.0"
        )
        upload_resp = self.session.post(
            upload_url,
            data=image_bytes,
            headers={
                "x-nos-token": result["token"],
                "Content-Type": content_type,
            },
            timeout=30,
        )
        if upload_resp.status_code >= 400:
            raise RuntimeError(f"上传推荐封面失败: HTTP {upload_resp.status_code}")

        pic_resp = {}
        try:
            pic_resp = self.session.get(
                self.api["event_img"],
                params={"imgid": result.get("docId"), "format": ext},
                timeout=20,
            ).json()
        except Exception as e:
            self.logger.warning(f"网页封面信息读取失败，改用加密接口: {e}")
        pic_info = pic_resp.get("picInfo") or {}
        if pic_resp.get("code") != 200 or not pic_info.get("originId"):
            pic_resp = self.client.eapi_post(
                self.api["event_img_eapi"],
                "/api/upload/event/img/v1",
                {"imgid": str(result.get("docId") or ""), "format": ext},
            )
            pic_info = pic_resp.get("picInfo") or {}
        if pic_resp.get("code") != 200 or not pic_info.get("originId"):
            raise RuntimeError(f"获取推荐封面信息失败: {pic_resp}")

        pics = [{
            "originId": str(pic_info.get("originId")),
            "squareId": str(pic_info.get("squareId") or pic_info.get("originId")),
            "rectangleId": str(pic_info.get("rectangleId") or pic_info.get("originId")),
            "pcSquareId": str(pic_info.get("pcSquareId") or pic_info.get("originId")),
            "pcRectangleId": str(pic_info.get("pcRectangleId") or pic_info.get("originId")),
            "originJpgId": str(pic_info.get("originJpgId") or pic_info.get("originId")),
            "width": int(pic_info.get("width") or 0),
            "height": int(pic_info.get("height") or 0),
            "index": 0,
        }]
        return json.dumps(pics, ensure_ascii=False)

    def _download_cover(self, cover_url: str) -> Tuple[bytes, str, str]:
        parsed = urlparse(cover_url)
        query = "param=1080y1080"
        download_url = urlunparse(parsed._replace(query=query, scheme="https"))
        response = self.session.get(download_url, timeout=20)
        response.raise_for_status()
        data = response.content
        if data.startswith(b"\x89PNG"):
            return data, "png", "image/png"
        return data, "jpg", "image/jpeg"

    def _report(self, work: Dict, interact_type: str, biz_id: Optional[int]) -> None:
        response = self.client.weapi_post(
            f"{self.api['report']}?csrf_token={self.client.csrf()}",
            {
                "workId": work["id"],
                "resourceId": work["resourceId"],
                "bizResourceId": "" if not biz_id else str(biz_id),
                "interactType": interact_type,
            },
            headers={"Referer": "https://mp.music.163.com/"},
        )
        data = response.get("data")
        interact_ok = True
        if isinstance(data, dict) and "interactResult" in data:
            interact_ok = bool(data.get("interactResult"))
        if response.get("code") != 200 or not interact_ok:
            if interact_type == "PUBLISH_COMMENT":
                time.sleep(3)
                response = self.client.weapi_post(
                    f"{self.api['report']}?csrf_token={self.client.csrf()}",
                    {
                        "workId": work["id"],
                        "resourceId": work["resourceId"],
                        "bizResourceId": "" if not biz_id else str(biz_id),
                        "interactType": interact_type,
                    },
                    headers={"Referer": "https://mp.music.163.com/"},
                )
                data = response.get("data")
                interact_ok = True
                if isinstance(data, dict) and "interactResult" in data:
                    interact_ok = bool(data.get("interactResult"))
            if response.get("code") != 200 or not interact_ok:
                raise RuntimeError(
                    f"{interact_type} 上报失败: {response.get('message') or response.get('msg') or '未知错误'}"
                )
        self.logger.info(f"歌曲 {work.get('name')} {interact_type} 上报成功")

    def _user_id(self) -> int:
        response = self.session.get(self.api["user_info"]).json()
        user_id = ((response.get("profile") or {}).get("userId")) or ((response.get("account") or {}).get("id"))
        if not user_id:
            raise RuntimeError("无法获取当前账号 ID")
        return int(user_id)

    @staticmethod
    def _render_template(template: str, work: Dict) -> str:
        text = template.replace("{name}", work.get("name") or "").replace("{artist}", work.get("authorName") or "")
        text = text.strip()
        if not text:
            raise RuntimeError("推荐文案不能为空")
        return text[:500]

    @staticmethod
    def _build_topics(item: Dict) -> List[Dict]:
        topics = []
        for topic in item.get("relatedTopics") or []:
            topic_id = str(topic.get("topicId") or "")
            topic_name = topic.get("topicName") or ""
            if topic_id and topic_name:
                topics.append({
                    "id": topic_id,
                    "name": topic_name,
                    "type": 2,
                    "selected": True,
                })
        return topics or [DEFAULT_TOPIC]

    def _publish_with_fallback(
        self,
        eapi_url: str,
        eapi_path: str,
        weapi_url: str,
        payload: Dict,
    ) -> Dict:
        headers = {"Referer": "https://mp.music.163.com/"}
        try:
            response = self.client.eapi_post(eapi_url, eapi_path, payload, headers=headers)
            if response.get("code") == 200:
                return response
            self.logger.warning(
                f"加密发布未成功，改用网页接口: {response.get('message') or response.get('msg') or response.get('code')}"
            )
        except Exception as e:
            self.logger.warning(f"加密发布失败，改用网页接口: {e}")
        return self.client.weapi_post(weapi_url, payload, headers=headers)

    @staticmethod
    def _extract_event_id(response: Dict) -> int:
        event = response.get("event") or {}
        for value in (response.get("id"), event.get("id")):
            try:
                event_id = int(value)
            except (TypeError, ValueError):
                continue
            if event_id > 0:
                return event_id
        return 0
