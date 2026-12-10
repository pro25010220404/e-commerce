from app.services.text import clean_review, dedupe_key, desensitize


def test_clean_review_removes_markup_emoji_and_whitespace():
    assert clean_review("<p>面料 😀 很舒服</p>\n\n  不闷汗  ") == "面料 很舒服 不闷汗"


def test_desensitize_masks_phone_id_address_and_nickname():
    raw = "我住浙江省杭州市西湖区文三路123号5幢301室，电话 13812345678，身份证 110101199001011234，@小明"
    masked = desensitize(raw)

    assert "138****5678" in masked
    assert "110101********1234" in masked
    assert "[地址已隐藏]" in masked
    assert "@小***" in masked
    assert "13812345678" not in masked
    assert "文三路" not in masked
    assert "110101199001011234" not in masked


def test_dedupe_key_is_stable_and_scoped():
    first = dedupe_key(1, "douyin", "面料很舒服")
    assert first == dedupe_key(1, "douyin", "面料很舒服")
    assert first != dedupe_key(2, "douyin", "面料很舒服")
    assert first != dedupe_key(1, "xlsx", "面料很舒服")
    assert first != dedupe_key(1, "douyin", "面料一般")
    assert len(first) == 64
