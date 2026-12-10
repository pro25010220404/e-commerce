import hashlib
import html
import re

TAG_PATTERN = re.compile(r"<[^>]+>")
EMOJI_PATTERN = re.compile(
    "["
    "\U0001f1e6-\U0001f1ff"
    "\U0001f300-\U0001f5ff"
    "\U0001f600-\U0001f64f"
    "\U0001f680-\U0001f6ff"
    "\U0001f700-\U0001f77f"
    "\U0001f780-\U0001f7ff"
    "\U0001f800-\U0001f8ff"
    "\U0001f900-\U0001f9ff"
    "\U0001fa00-\U0001faff"
    "\U00002600-\U000026ff"
    "\U00002700-\U000027bf"
    "﻿​‌‍️"
    "]+"
)
WHITESPACE_PATTERN = re.compile(r"\s+")
ID_CARD_PATTERN = re.compile(r"(?<!\d)(\d{17}[\dXx]|\d{15})(?!\d)")
PHONE_PATTERN = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
ADDRESS_PATTERN = re.compile(
    r"(?:[一-龥]{2,10}(?:省|市|区|县|镇|街道))"
    r"(?:[一-龥A-Za-z0-9]{0,25}(?:路|街|巷|号|栋|幢|单元|室|楼)){1,8}"
)
NICKNAME_PATTERN = re.compile(r"@([\w一-龥]{2,20})")


def clean_review(text: str) -> str:
    """去掉 HTML 标签、表情与多余空白，保留用户原话的语义。"""
    if not text:
        return ""
    value = html.unescape(str(text))
    value = TAG_PATTERN.sub(" ", value)
    value = EMOJI_PATTERN.sub("", value)
    value = WHITESPACE_PATTERN.sub(" ", value)
    return value.strip()


def _mask_id_card(match: re.Match) -> str:
    value = match.group(1)
    return f"{value[:6]}{'*' * (len(value) - 10)}{value[-4:]}"


def _mask_phone(match: re.Match) -> str:
    value = match.group(1)
    return f"{value[:3]}****{value[-4:]}"


def _mask_nickname(match: re.Match) -> str:
    return f"@{match.group(1)[0]}***"


def desensitize(text: str) -> str:
    """手机号、身份证、详细地址与 @昵称打码；文本其余部分保持原样。"""
    if not text:
        return ""
    value = ID_CARD_PATTERN.sub(_mask_id_card, text)
    value = PHONE_PATTERN.sub(_mask_phone, value)
    value = ADDRESS_PATTERN.sub("[地址已隐藏]", value)
    value = NICKNAME_PATTERN.sub(_mask_nickname, value)
    return value.strip()


def dedupe_key(merchant_id: int, source: str, text: str) -> str:
    """同一商家、同一来源、同一文本产生稳定指纹，用于导入去重。"""
    raw = f"{merchant_id}\x1f{source}\x1f{text}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
