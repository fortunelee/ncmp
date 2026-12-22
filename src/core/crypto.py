import base64
import codecs
import gzip
import hashlib
import json
import random
import string
from typing import Dict, Tuple, Union

from Crypto.Cipher import AES


WEAPI_AES_KEY = "0CoJUm6Qyw8W8jud"
WEAPI_IV = "0102030405060708"
WEAPI_PUB_KEY = "010001"
WEAPI_MODULUS = (
    "00e0b509f6259df8642dbc35662901477df22677ec152b5ff68ace615bb7b725152b3ab17a876aea8a5aa76d2e417629ec4ee341f56135fccf695280104e0312ecbda92557c93870114af6c9d05c4f7f0c3685b7a46bee255932575cce10b424d813cfe4875d3e82047b97ddef52741d546b8e289dc6935b3ece0462db0a22b8e7"
)
EAPI_KEY = b"e82ckenh8dichen8"


def _random_string(length: int) -> str:
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(length))


def _pad_pkcs7(text: str) -> bytes:
    pad = 16 - len(text) % 16
    return (text + chr(pad) * pad).encode("utf-8")


def _aes_cbc_encrypt(text: str, key: str) -> str:
    encryptor = AES.new(key.encode("utf-8"), AES.MODE_CBC, WEAPI_IV.encode("utf-8"))
    return base64.b64encode(encryptor.encrypt(_pad_pkcs7(text))).decode("utf-8")


def weapi_encrypt(data: Dict) -> Tuple[str, str]:
    """生成 weapi 请求所需的 params 和 encSecKey"""
    random_str = _random_string(16)
    params = _aes_cbc_encrypt(json.dumps(data), WEAPI_AES_KEY)
    params = _aes_cbc_encrypt(params, random_str)

    reversed_key = random_str[::-1]
    rs = int(codecs.encode(reversed_key.encode("utf-8"), "hex_codec"), 16)
    rs = pow(rs, int(WEAPI_PUB_KEY, 16), int(WEAPI_MODULUS, 16))
    enc_sec_key = format(rs, "x").zfill(256)
    return params, enc_sec_key


def eapi_encrypt(url_path: str, data: Dict) -> str:
    """生成 eapi 请求所需的 params"""
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    digest = hashlib.md5(f"nobody{url_path}use{payload}md5forencrypt".encode("utf-8")).hexdigest()
    raw = f"{url_path}-36cd479b6b5-{payload}-36cd479b6b5-{digest}".encode("utf-8")
    pad = 16 - len(raw) % 16
    encryptor = AES.new(EAPI_KEY, AES.MODE_ECB)
    return encryptor.encrypt(raw + bytes([pad]) * pad).hex().upper()


def _pkcs7_unpad(data: bytes) -> bytes:
    if not data:
        raise ValueError("empty eapi payload")
    pad = data[-1]
    if pad < 1 or pad > 16 or data[-pad:] != bytes([pad]) * pad:
        raise ValueError("invalid PKCS7 padding")
    return data[:-pad]


def eapi_decrypt(content: Union[bytes, str]) -> Dict:
    """解密 eapi 响应；明文 JSON 直接解析"""
    if isinstance(content, str):
        raw_text = content.strip()
        if raw_text.startswith("{") or raw_text.startswith("["):
            return json.loads(raw_text)
        content_bytes = bytes.fromhex(raw_text) if raw_text else b""
    else:
        content_bytes = content or b""
        stripped = content_bytes.lstrip()
        if stripped.startswith(b"{") or stripped.startswith(b"["):
            return json.loads(stripped.decode("utf-8"))
        try:
            as_text = content_bytes.decode("utf-8").strip()
            if as_text and all(ch in "0123456789abcdefABCDEF" for ch in as_text) and len(as_text) % 2 == 0:
                content_bytes = bytes.fromhex(as_text)
        except UnicodeDecodeError:
            pass

    encryptor = AES.new(EAPI_KEY, AES.MODE_ECB)
    decrypted = _pkcs7_unpad(encryptor.decrypt(content_bytes))
    if decrypted[:2] == b"\x1f\x8b":
        decrypted = gzip.decompress(decrypted)
    return json.loads(decrypted.decode("utf-8"))
