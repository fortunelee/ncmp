from typing import Any, Dict, Optional

import requests

from .crypto import eapi_decrypt, eapi_encrypt, weapi_encrypt


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 CloudMusic/0.1.1"
    ),
    "Referer": "https://music.163.com/",
}


class EncryptedClient:
    def __init__(self, session: requests.Session):
        self.session = session
        for key, value in DEFAULT_HEADERS.items():
            self.session.headers.setdefault(key, value)

    def csrf(self) -> str:
        return str(self.session.cookies.get("__csrf") or "")

    def weapi_post(
        self,
        url: str,
        data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        payload = dict(data or {})
        payload.setdefault("csrf_token", self.csrf())
        params, enc_sec_key = weapi_encrypt(payload)
        response = self.session.post(
            url,
            data={"params": params, "encSecKey": enc_sec_key},
            headers=headers,
            timeout=30,
        )
        return response.json()

    def eapi_post(
        self,
        url: str,
        api_path: str,
        data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        payload = dict(data or {})
        payload.setdefault("csrf_token", self.csrf())
        payload.setdefault("header", "{}")
        payload.setdefault("e_r", True)
        response = self.session.post(
            url,
            data={"params": eapi_encrypt(api_path, payload)},
            headers=headers,
            timeout=30,
        )
        return eapi_decrypt(response.content)
