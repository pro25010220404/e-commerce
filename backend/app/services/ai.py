"""Mock AI provider.

The API shape mirrors what a real LLM/RAG pipeline would return.
Replace the bodies with LiteLLM / RAG calls without changing routers.
"""
from __future__ import annotations

import random
from typing import Any


def split_points(raw: str) -> list[str]:
    return [p.strip() for p in (raw or "").split("|") if p.strip()]


def diagnose_merchant(merchant) -> dict[str, Any]:
    total = round(
        merchant.score_content * 0.25
        + merchant.score_product * 0.25
        + merchant.score_conversion * 0.2
        + merchant.score_fulfillment * 0.15
        + merchant.score_compliance * 0.15
    )
    recommendations = [
        {"priority": "P0", "text": "补齐商品检测报告与安全类别，避免功效与材质表述风险"},
        {"priority": "P1", "text": "把评论里的高频异议做成 3 条答疑短视频，降低退货"},
        {"priority": "P2", "text": "直播切片每周固定 20 条，二次分发到短视频账号"},
    ]
    if merchant.score_content < 70:
        recommendations.insert(0, {"priority": "P0", "text": "内容更新不足：先把周更 20 条跑稳，再谈投流"})
    return {
        "overall": total,
        "dimensions": [
            {"key": "content", "label": "内容力", "score": merchant.score_content},
            {"key": "product", "label": "商品力", "score": merchant.score_product},
            {"key": "conversion", "label": "转化力", "score": merchant.score_conversion},
            {"key": "fulfillment", "label": "履约力", "score": merchant.score_fulfillment},
            {"key": "compliance", "label": "合规力", "score": merchant.score_compliance},
        ],
        "recommendations": recommendations,
        "model": "mock-diagnosis-v1",
    }


def analyze_reviews(merchant, product=None) -> list[dict[str, Any]]:
    name = product.name if product else merchant.category
    points = split_points(product.selling_points) if product else ["纯棉手感", "活性印染", "尺寸齐全"]
    p1 = points[0] if points else "纯棉手感"
    p2 = points[1] if len(points) > 1 else "做工细节"
    return [
        {
            "kind": "persona",
            "title": "第一次自己买床品的学生",
            "detail": "预算 200–300 元，优先看尺寸、是否掉色、能不能机洗；对支数没有概念。",
            "evidence": "“1.5 米的床买多大？商品页写得太复杂了。”",
            "confidence": "高",
            "source_count": 186,
        },
        {
            "kind": "persona",
            "title": "租房改善型青年",
            "detail": "愿意为颜值和触感多付 50–100 元，关注铺床效果和拍照质感。",
            "evidence": "“想要酒店那种奶白色，但怕实物偏灰。”",
            "confidence": "中",
            "source_count": 142,
        },
        {
            "kind": "pain",
            "title": "怕起球、怕掉色",
            "detail": "洗涤后起球和掉色是评论中最集中的负反馈，用户会把问题归因到“假纯棉”。",
            "evidence": "“洗了一次就起球，客服说正常。”",
            "confidence": "高",
            "source_count": 233,
        },
        {
            "kind": "pain",
            "title": "色差和尺寸不合",
            "detail": "直播间灯光导致颜色偏差，1.5m/1.8m 尺寸说明不清，退货集中在两类问题。",
            "evidence": "“直播间是奶白，收到是灰白。” / “套上去小一圈。”",
            "confidence": "高",
            "source_count": 198,
        },
        {
            "kind": "selling_point",
            "title": f"{p1}，但要用对比证明",
            "detail": f"不要只说“{p1}”，要拍洗前洗后、手感和透光对比；一条视频只讲一个证据。",
            "evidence": "“摸起来确实比之前买的软，但不知道是不是纯棉。”",
            "confidence": "中",
            "source_count": 120,
        },
        {
            "kind": "selling_point",
            "title": f"{p2}，适合做细节特写",
            "detail": f"把{p2}放到 3 秒特写里，配一句“这里能看出差别”，比口播参数更容易被看完。",
            "evidence": "“走线挺整齐的，边角没有线头。”",
            "confidence": "中",
            "source_count": 96,
        },
        {
            "kind": "angle",
            "title": "30 秒看懂四件套参数",
            "detail": "支数、密度、安全类别、工艺四个点，用一张手写卡片逐个解释。",
            "evidence": "“40 支和 60 支到底差在哪？”",
            "confidence": "高",
            "source_count": 87,
        },
    ]


def generate_scripts(merchant, product, objective: str, tone: str, duration: int) -> list[dict[str, Any]]:
    points = split_points(product.selling_points) if product else ["纯棉手感", "活性印染"]
    p1 = points[0] if points else "纯棉手感"
    p2 = points[1] if len(points) > 1 else "做工细节"
    product_name = product.name if product else merchant.category
    price = int(product.price) if product else 299
    variants = [
        {
            "label": "A / 痛点型",
            "hook": "为什么你买的四件套，洗两次就起球？",
            "angle": "先讲问题，再给判断标准，最后落到商品",
            "scenes": [
                {"range": "0-3s", "visual": "起球特写 + 红笔圈出", "voiceover": "先别急着怪自己买便宜了。"},
                {"range": "3-12s", "visual": "面料近景、手搓", "voiceover": f"看{p1}，不是看主播说得多好听。"},
                {"range": "12-24s", "visual": "洗涤前后对比", "voiceover": "洗一次、搓三次，再看表面。"},
                {"range": "24-30s", "visual": "商品卡 + 价格", "voiceover": f"{price} 元，先把参数看清楚再下单。"},
            ],
        },
        {
            "label": "B / 反差型",
            "hook": f"{price} 元和 899 元的四件套，差在哪？",
            "angle": "用价格差制造好奇，拆解面料、工艺、售后",
            "scenes": [
                {"range": "0-3s", "visual": "两套床品并排", "voiceover": "左边 299，右边 899，差距不在花色。"},
                {"range": "3-12s", "visual": "支数卡片 + 面料特写", "voiceover": f"先看{p1}，再看{p2}。"},
                {"range": "12-24s", "visual": "走线、包边、拉链", "voiceover": "贵的地方，通常藏在看不见的细节里。"},
                {"range": "24-30s", "visual": "实铺效果", "voiceover": "预算有限，就把钱花在每天贴身的那一层。"},
            ],
        },
        {
            "label": "C / 场景型",
            "hook": "1.5 米出租屋，怎么铺出酒店感？",
            "angle": "用宿舍/租房场景带入，降低决策门槛",
            "scenes": [
                {"range": "0-3s", "visual": "窄床全景", "voiceover": "房间小，不代表床品要将就。"},
                {"range": "3-12s", "visual": "铺床过程", "voiceover": "先选低饱和色，再把枕头拍松。"},
                {"range": "12-24s", "visual": "细节：被角、枕套", "voiceover": f"{p1}，贴身那面要舒服。"},
                {"range": "24-30s", "visual": "全景 + 商品卡", "voiceover": "同样的房间，换一套床品就像换了个空间。"},
            ],
        },
    ]
    return [
        {
            **v,
            "duration": duration,
            "tone": tone,
            "objective": objective,
            "selling_points": points[:3],
            "evidence": [f"评论原话：{p1}摸起来确实比之前软", "商品资料：检测报告与安全类别待补充"],
            "confidence": ["高", "中", "中"][i],
            "cost_cents": [6, 5, 7][i],
            "ai_generated": True,
            "model": "mock-script-v1",
        }
        for i, v in enumerate(variants)
    ]


def process_live_session(session) -> list[dict[str, Any]]:
    random.seed(session.id * 17)
    reasons = [
        "讲清 60 支与 40 支的区别，观众提问密集",
        "价格机制讲解完整，出现“299 到手”关键词",
        "洗涤前后对比，情绪高点",
        "回答尺寸问题，适合做答疑切片",
        "主播展示包边细节，画面稳定",
        "直播间优惠倒计时，节奏紧凑",
        "用户原话反馈，可信度高",
        "换季搭配建议，适合场景种草",
    ]
    clips = []
    cursor = 120_000
    for i in range(8):
        length = random.randint(28_000, 52_000)
        clips.append(
            {
                "start_ms": cursor,
                "end_ms": cursor + length,
                "score": 92 - i * 4,
                "reason": reasons[i],
                "status": "candidate",
            }
        )
        cursor += length + random.randint(180_000, 420_000)
    return clips


def weekly_summary(merchant_name: str, metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "merchant": merchant_name,
        "summary": (
            f"本周共采集 {metrics.get('contents', 0)} 条内容、{metrics.get('sessions', 0)} 场直播。"
            f"播放量 {metrics.get('plays', 0):,}，成交 {metrics.get('orders', 0)} 单，GMV {metrics.get('gmv', 0):,.0f} 元。"
            "参数翻译类内容的完播和点击高于纯展示类，下周建议把“洗后对比”和“尺寸答疑”各加拍 3 条。"
        ),
        "next_actions": [
            "把本周 TOP2 内容拆成 3 个新钩子，继续测试开头",
            "直播切片优先发“价格机制”和“尺寸答疑”两类",
            "向商家索要最新检测报告，补齐合规素材",
        ],
    }
