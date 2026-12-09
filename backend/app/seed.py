import json
import random
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .models import Clip, Content, Insight, LiveSession, Merchant, MetricSnapshot, Product
from .services.ai import analyze_reviews, generate_scripts, process_live_session


def seed(db: Session) -> None:
    if db.query(Merchant).count() > 0:
        return

    random.seed(20261209)
    now = datetime.utcnow()

    merchants_data = [
        {
            "name": "棉序家居",
            "category": "床品四件套",
            "city": "南通",
            "contact": "周经理",
            "store_url": "https://haohuo.jinritemai.com/views/shop/index?id=mianxu",
            "status": "active",
            "scores": (82, 74, 68, 86, 90),
            "gmv": 42800,
            "followers": 12800,
        },
        {
            "name": "眠川家纺",
            "category": "床品四件套",
            "city": "苏州",
            "contact": "林女士",
            "store_url": "https://haohuo.jinritemai.com/views/shop/index?id=mianchuan",
            "status": "active",
            "scores": (76, 80, 64, 78, 84),
            "gmv": 31600,
            "followers": 8600,
        },
        {
            "name": "白露生活",
            "category": "家居日用",
            "city": "杭州",
            "contact": "陈先生",
            "store_url": "https://haohuo.jinritemai.com/views/shop/index?id=bailu",
            "status": "pilot",
            "scores": (64, 72, 58, 80, 88),
            "gmv": 18600,
            "followers": 4300,
        },
    ]

    merchants: list[Merchant] = []
    for m in merchants_data:
        merchant = Merchant(
            name=m["name"],
            category=m["category"],
            city=m["city"],
            contact=m["contact"],
            store_url=m["store_url"],
            status=m["status"],
            score_content=m["scores"][0],
            score_product=m["scores"][1],
            score_conversion=m["scores"][2],
            score_fulfillment=m["scores"][3],
            score_compliance=m["scores"][4],
            gmv_month=m["gmv"],
            followers=m["followers"],
        )
        db.add(merchant)
        merchants.append(merchant)
    db.flush()

    products_data = [
        (merchants[0], "60支长绒棉四件套·奶白", "M-60-NB", 299, 150, 0.2, 320, "60支长绒棉|活性印染|1.5/1.8m|A类标准"),
        (merchants[0], "40支纯棉四件套·浅灰", "M-40-LG", 199, 100, 0.2, 460, "40支纯棉|亲肤|易洗|多色"),
        (merchants[0], "提花婚庆四件套·酒红", "M-JH-RD", 399, 200, 0.18, 120, "提花工艺|婚庆场景|礼盒装"),
        (merchants[1], "水洗棉四件套·燕麦", "C-WS-OT", 259, 128, 0.22, 210, "水洗棉|柔软|低饱和|四季通用"),
        (merchants[1], "磨毛四件套·深灰", "C-MM-DG", 229, 115, 0.22, 180, "磨毛|保暖|秋冬|不掉毛"),
        (merchants[2], "可水洗收纳箱", "B-SN-01", 89, 38, 0.28, 600, "可水洗|大容量|折叠"),
        (merchants[2], "香薰蜡烛·雪松", "B-AR-02", 129, 52, 0.28, 240, "植物蜡|雪松香|礼盒"),
    ]
    products: list[Product] = []
    for merchant, name, sku, price, cost, rate, stock, points in products_data:
        product = Product(
            merchant_id=merchant.id,
            name=name,
            sku=sku,
            price=price,
            cost=cost,
            commission_rate=rate,
            stock=stock,
            selling_points=points,
        )
        db.add(product)
        products.append(product)
    db.flush()

    # Insights
    for merchant in merchants:
        product = next(p for p in products if p.merchant_id == merchant.id)
        rows = analyze_reviews(merchant, product)
        for row in rows:
            db.add(
                Insight(
                    merchant_id=merchant.id,
                    product_id=product.id,
                    kind=row["kind"],
                    title=row["title"],
                    detail=row["detail"],
                    evidence=row["evidence"],
                    confidence=row["confidence"],
                    source_count=row["source_count"],
                )
            )

    # Contents
    statuses = ["published", "published", "published", "ready", "review", "draft"]
    for mi, merchant in enumerate(merchants):
        merchant_products = [p for p in products if p.merchant_id == merchant.id]
        for i, status in enumerate(statuses):
            product = merchant_products[i % len(merchant_products)]
            scripts = generate_scripts(merchant, product, "卖点种草", "真实、克制", 30)
            script = scripts[i % len(scripts)]
            content = Content(
                merchant_id=merchant.id,
                product_id=product.id,
                title=f"{product.name}｜{script['label']}",
                content_type="video",
                hook=script["hook"],
                status=status,
                script_json=json.dumps(script, ensure_ascii=False),
                evidence=json.dumps(script["evidence"], ensure_ascii=False),
                confidence=script["confidence"],
                ai_generated=True,
                cost_cents=script["cost_cents"],
                created_at=now - timedelta(days=14 - i * 2),
                published_at=now - timedelta(days=12 - i * 2) if status == "published" else None,
            )
            db.add(content)
            db.flush()

            if status == "published":
                base_plays = [86000, 42000, 21000][i % 3] + mi * 3000
                db.add(
                    MetricSnapshot(
                        merchant_id=merchant.id,
                        content_id=content.id,
                        captured_at=now - timedelta(days=max(1, 10 - i)),
                        plays=base_plays,
                        likes=int(base_plays * 0.045),
                        followers_delta=int(base_plays * 0.004),
                        orders=max(1, int(base_plays * 0.0012)),
                        gmv=round(base_plays * 0.0012 * product.price, 2),
                        source="mock",
                    )
                )

    # Daily merchant metrics for charts
    for merchant in merchants:
        base = merchant.gmv_month / 30
        for d in range(13, -1, -1):
            day = now - timedelta(days=d)
            wave = 1 + 0.18 * ((d % 5) - 2) / 2
            db.add(
                MetricSnapshot(
                    merchant_id=merchant.id,
                    captured_at=day,
                    plays=int(28000 * wave + random.randint(-3000, 5000)),
                    likes=int(1200 * wave),
                    followers_delta=int(90 * wave),
                    orders=int(base / 280 * wave),
                    gmv=round(base * wave, 2),
                    source="mock",
                )
            )

    # Live sessions + clips
    for idx, merchant in enumerate(merchants[:2]):
        session = LiveSession(
            merchant_id=merchant.id,
            title=f"{merchant.name} · 换季床品专场",
            started_at=now - timedelta(days=2 + idx),
            duration_min=120,
            status="done",
            clip_count=8,
        )
        db.add(session)
        db.flush()
        for clip in process_live_session(session):
            db.add(
                Clip(
                    session_id=session.id,
                    start_ms=clip["start_ms"],
                    end_ms=clip["end_ms"],
                    score=clip["score"],
                    reason=clip["reason"],
                    status="candidate",
                )
            )

    db.commit()
