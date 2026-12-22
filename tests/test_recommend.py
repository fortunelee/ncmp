import os
import sys
import unittest

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.core.crypto import eapi_decrypt, eapi_encrypt, weapi_encrypt
from src.core.tasks.recommend import RecommendTask


class RecommendHelperTest(unittest.TestCase):
    def test_weapi_encrypt_returns_params_and_key(self):
        params, enc_sec_key = weapi_encrypt({"csrf_token": "abc"})
        self.assertTrue(params)
        self.assertEqual(len(enc_sec_key), 256)

    def test_eapi_encrypt_supports_chinese_payload(self):
        encrypted = eapi_encrypt("/api/note/share/friends/resource", {"msg": "今日推荐：测试歌曲"})
        self.assertTrue(encrypted)
        self.assertEqual(encrypted, encrypted.upper())
        self.assertEqual(len(encrypted) % 32, 0)

    def test_eapi_decrypt_plain_json(self):
        self.assertEqual(eapi_decrypt(b'{"code":200}'), {"code": 200})

    def test_render_template_replaces_placeholders(self):
        text = RecommendTask._render_template(
            "今日推荐：{artist} 的《{name}》。旋律很耐听，分享给大家。",
            {"name": "夜航", "authorName": "蓝色浪子"},
        )
        self.assertEqual(text, "今日推荐：蓝色浪子 的《夜航》。旋律很耐听，分享给大家。")

    def test_completed_requires_note_and_comment(self):
        self.assertFalse(RecommendTask._is_completed({"publishEvent": True, "publishComment": False}))
        self.assertTrue(RecommendTask._is_completed({"publishEvent": True, "publishComment": True}))

    def test_merge_items_keeps_completed_flags(self):
        merged = RecommendTask._merge_items(
            [{"work": {"id": 1}, "publishEvent": True, "publishComment": False, "canInteract": True}],
            [{"work": {"id": 1}, "publishEvent": False, "publishComment": True, "canInteract": True}],
        )
        self.assertEqual(len(merged), 1)
        self.assertTrue(merged[0]["publishEvent"])
        self.assertTrue(merged[0]["publishComment"])


if __name__ == "__main__":
    unittest.main()
