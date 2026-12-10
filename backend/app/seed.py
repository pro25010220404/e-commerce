import json
import random
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .core.security import hash_password
from .models import (
    Clip,
    Content,
    Insight,
    KnowledgeItem,
    LiveSession,
    Merchant,
    MetricSnapshot,
    Product,
    PromptTemplate,
    Review,
    User,
)
from .services.ai import analyze_reviews, generate_scripts, process_live_session
from .services.rag import index_knowledge
from .services.text import clean_review, dedupe_key, desensitize

DEMO_USERS = [
    ("admin", "yanxuan2026", "项目负责人", "admin"),
    ("operator", "operator2026", "商家运营", "operator"),
    ("editor", "editor2026", "内容编导", "editor"),
    ("clipper", "clipper2026", "视频剪辑", "clipper"),
    ("host", "host2026", "直播主播", "host"),
]


def seed_users(db: Session) -> None:
    """演示账号幂等写入：密码只存 PBKDF2 哈希，不存明文。"""
    created = False
    for username, password, name, role in DEMO_USERS:
        if db.query(User).filter(User.username == username).first():
            continue
        db.add(
            User(
                username=username,
                password_hash=hash_password(password),
                name=name,
                role=role,
                status="active",
            )
        )
        created = True
    if created:
        db.commit()


def _seed_demo(db: Session) -> None:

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
            "tier": "S",
            "contract_no": "YXS-2026-001",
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
            "tier": "A",
            "contract_no": "YXS-2026-002",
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
            "tier": "B",
            "contract_no": "YXS-2026-003",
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
            contract_no=m["contract_no"],
            data_auth_scope=json.dumps(
                {"product": True, "review": True, "metric": True, "live": True, "order": False},
                ensure_ascii=False,
            ),
            tier=m["tier"],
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
            title=name,
            sku=sku,
            price=price,
            cost=cost,
            commission_rate=rate,
            stock=stock,
            selling_points=points,
            attributes=json.dumps(
                {"sku": sku, "price": price, "selling_points": points.split("|")},
                ensure_ascii=False,
            ),
            qualification=json.dumps(
                {"standard": "GB 18401 A类", "report_no": f"QC-{sku}", "verified": True},
                ensure_ascii=False,
            ),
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
                    type=row["kind"],
                    payload=json.dumps(row, ensure_ascii=False),
                    model_version="mock-insight-v1",
                    prompt_version="insight.v1",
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
                asset_urls=json.dumps(
                    [f"https://cdn.example.com/yanxuan/{product.sku}/cover.jpg"],
                    ensure_ascii=False,
                ),
                qc=json.dumps(
                    {"passed": status != "review", "checks": ["极限词", "价格一致", "AI标识"]},
                    ensure_ascii=False,
                ),
                ai_label=True,
                model_version="mock-script-v1",
                prompt_version="script.v1",
                input_refs=json.dumps(
                    {"product_id": product.id, "insight_ids": [], "knowledge_ids": []},
                    ensure_ascii=False,
                ),
                latency_ms=random.randint(800, 2400),
                human_edit_ratio=0.15 if status in ("published", "ready") else 0.0,
                reject_reason="价格表述需复核" if status == "review" else None,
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
                        window="24h",
                        comments=int(base_plays * 0.006),
                        shares=int(base_plays * 0.002),
                        payers=max(1, int(base_plays * 0.0012)),
                        raw=json.dumps({"plays": base_plays}, ensure_ascii=False),
                        attribution="high",
                        link_code=f"YX{content.id:04d}",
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
                    window="24h",
                    comments=int(1200 * wave * 0.12),
                    shares=int(1200 * wave * 0.03),
                    payers=int(base / 280 * wave * 0.9),
                    attribution="medium",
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
            recording_url=f"https://cdn.example.com/yanxuan/live/{idx + 1}.mp4",
            asr_status="done",
            summary=f"{merchant.name}换季床品专场：重点讲解四件套面料、尺寸与清洗保养。",
            duration_s=120 * 60,
        )
        db.add(session)
        db.flush()
        merchant_products = [p for p in products if p.merchant_id == merchant.id]
        for clip in process_live_session(session):
            db.add(
                Clip(
                    session_id=session.id,
                    start_ms=clip["start_ms"],
                    end_ms=clip["end_ms"],
                    score=clip["score"],
                    reason=clip["reason"],
                    status="candidate",
                    product_id=merchant_products[0].id if merchant_products else None,
                    transcript=f"主播讲解：{clip['reason']}",
                )
            )

    db.commit()


CRAFT_TEMPLATES = [
    "采用 60 支长绒棉，纤维长度高于普通棉，手感更细腻，洗后不易起球。",
    "活性印染工艺，色牢度达到 4 级以上，首次清洗出现少量浮色属于正常现象。",
    "面料经过预缩水处理，按标准水温洗涤后缩水率控制在 3% 以内。",
    "四件套采用包边缝制，走线密度高，长期使用不易开线。",
    "被套内侧设置固定带，与被芯连接后不易跑位，铺床更平整。",
    "成品经过两次水洗定型，开封后无明显浆感，可直接贴身使用。",
]

FAQ_TEMPLATES = [
    ("会不会掉色", "活性印染色牢度 4 级以上，首次清洗有少量浮色属正常，建议冷水单独洗涤。"),
    ("尺寸怎么选", "1.5m 床选 1.5m 规格，被套 200×230；1.8m 床选 1.8m 规格，被套 220×240。"),
    ("洗后缩水吗", "面料已预缩水，30℃ 以下机洗、自然晾干，缩水率控制在 3% 以内。"),
    ("会不会起球", "60 支长绒棉纱线毛羽少，正常洗涤和摩擦下不易起球，避免与硬物混洗。"),
    ("适合什么季节", "纯棉透气吸湿，四季可用；秋冬可搭配磨毛或加厚款提升保暖感。"),
    ("有异味吗", "成品经过环保助剂处理并充分水洗，开封轻微布料味通风后即可消散。"),
    ("怎么保养", "建议冷水或 30℃ 以下机洗，反面洗涤，避免长时间暴晒和高温烘干。"),
    ("发货时效", "现货商品 48 小时内发出，偏远地区物流时效顺延 1-2 天。"),
    ("支持退换吗", "未下水、未使用且吊牌完整的商品支持 7 天无理由退换，运费按平台规则执行。"),
]

QUALIFICATION_TEMPLATES = [
    ("执行标准", "产品执行 GB/T 22796 床上用品标准，安全类别符合 GB 18401 A 类。"),
    ("质检报告", "每批次附第三方质检报告，检测项目包含甲醛、pH 值、色牢度与断裂强力。"),
    ("品牌授权", "商家提供品牌授权链路与进货凭证，平台侧已完成资质核验。"),
    ("数据授权", "商家已授权商品、评论、直播与经营指标数据用于内容生产，订单原始数据不落库。"),
]

COMPLIANCE_TEMPLATES = [
    ("禁用极限词", "禁止使用「最好」「第一」「国家级」「顶级」等绝对化表述，改用可验证的工艺与参数描述。"),
    ("功效宣称", "不得宣称治疗、抗菌率 100% 等无检测依据的功效，涉及功能必须有报告编号。"),
    ("价格表述", "不得虚构原价或使用「全网最低」，促销价格需与后台活动信息一致。"),
]

REVIEW_TEMPLATES = [
    ("面料摸起来很柔软，贴身睡了一晚没有闷汗，颜色也和图片一致。", 5),
    ("四件套做工不错，走线整齐，洗过一次没有掉色，整体满意。", 5),
    ("尺寸刚好，被套固定带很实用，铺上去很平整。", 4),
    ("收到有一点布料味道，通风一天就没了，面料手感可以。", 4),
    ("颜色比想象中深一点，不过很耐脏，性价比还行。", 4),
    ("洗后稍微有点皱，熨一下就好，纯棉这样算正常。", 3),
    ("发货速度一般，东西本身没问题，包装可以再结实一点。", 3),
    ("用了两周没有起球，比之前买的厚实，准备再入一套。", 5),
    ("给父母买的，他们说盖着舒服，尺寸也合适。", 5),
    ("第一次洗有轻微浮色，按说明冷水洗后就好了。", 4),
]


def seed_knowledge(db: Session) -> None:
    """每家商家 30 条知识：参数、工艺、资质、FAQ、禁用词。"""
    for merchant in db.query(Merchant).order_by(Merchant.id).all():
        existing = db.query(KnowledgeItem).filter(KnowledgeItem.merchant_id == merchant.id).count()
        if existing > 0:
            continue
        products = (
            db.query(Product)
            .filter(Product.merchant_id == merchant.id)
            .order_by(Product.id)
            .all()
        )
        entries: list[tuple[str, str, str]] = []

        for index in range(8):
            product = products[index % len(products)] if products else None
            name = product.name if product else merchant.name
            price = product.price if product else 0
            points = (product.selling_points if product else "").replace("|", "、")
            entries.append(
                (
                    "product",
                    f"{name}·参数{index + 1}",
                    "\n".join(
                        [
                            f"品名：{name}",
                            f"所属商家：{merchant.name}",
                            f"价格：{price} 元",
                            f"卖点：{points}",
                            f"规格：{'1.5m/1.8m/2.0m 可选' if index % 2 == 0 else '标准四件套'}",
                            f"库存：{120 + index * 15} 件",
                        ]
                    ),
                )
            )
        for index, content in enumerate(CRAFT_TEMPLATES):
            entries.append(("craft", f"{merchant.name}·工艺说明{index + 1}", content))
        for index, (title, content) in enumerate(QUALIFICATION_TEMPLATES):
            entries.append(("qualification", f"{merchant.name}·{title}", content))
        for index, (question, answer) in enumerate(FAQ_TEMPLATES):
            entries.append(("faq", f"{merchant.name}·{question}", f"问：{question}\n答：{answer}"))
        for index, (title, content) in enumerate(COMPLIANCE_TEMPLATES):
            entries.append(("compliance", f"{merchant.name}·{title}", content))

        for item_type, title, content in entries:
            item = KnowledgeItem(
                merchant_id=merchant.id,
                type=item_type,
                title=title,
                content=content,
                source="seed",
                version=1,
                status="active",
            )
            db.add(item)
            db.flush()
            index_knowledge(db, item)
    db.commit()


def seed_reviews(db: Session) -> None:
    """每家商家 120 条评论；前 3 条含手机号与详细地址，验证脱敏。"""
    phases = ["第一次买", "用了一周", "洗过两次", "回购第二套"]
    feedback_rounds = ["初次反馈", "使用后反馈", "换洗后反馈"]
    for merchant in db.query(Merchant).order_by(Merchant.id).all():
        existing = db.query(Review).filter(Review.merchant_id == merchant.id).count()
        if existing > 0:
            continue
        products = (
            db.query(Product)
            .filter(Product.merchant_id == merchant.id)
            .order_by(Product.id)
            .all()
        )
        for index in range(120):
            template, rating = REVIEW_TEMPLATES[index % len(REVIEW_TEMPLATES)]
            product = products[index % len(products)] if products else None
            raw = (
                f"{template}，{phases[index // 30]}，"
                f"{product.name if product else merchant.name}（{feedback_rounds[(index // 10) % 3]}）"
            )
            if index < 3:
                raw += (
                    f"。我住在浙江省杭州市西湖区文三路{100 + index}号{index + 1}幢{301 + index}室，"
                    f"电话 1380000{index:04d}，有问题可以联系我@用户{index}"
                )
            text = desensitize(clean_review(raw))
            db.add(
                Review(
                    merchant_id=merchant.id,
                    product_id=product.id if product else None,
                    text=text,
                    rating=rating,
                    source="seed",
                    source_id=f"seed-{merchant.id}-{index}",
                    dedupe_key=dedupe_key(merchant.id, "seed", text),
                    is_clean=True,
                )
            )
    db.commit()


SEED_PROMPTS = [
    (
        "insight.extract",
        3,
        "insight",
        0.82,
        "从抖音商品评论中抽取人群、场景、痛点与卖点，只引用评论原文，不补充未出现的信息。",
    ),
    (
        "script.generate",
        4,
        "script",
        0.78,
        "你是抖音家居内容编导。基于给定卖点与证据生成 30 秒口播脚本，"
        "禁止编造参数、价格与功效，无依据时输出「资料不足」。",
    ),
    (
        "compliance.check",
        2,
        "compliance",
        0.95,
        "检查脚本中的极限词、虚假价格与无依据功效宣称，命中即标记风险等级与修改建议。",
    ),
]


def seed_prompts(db: Session) -> None:
    """演示提示词幂等写入；同名已有任何版本时不再插入，避免出现多个 active。"""
    created = False
    for name, version, category, eval_score, content in SEED_PROMPTS:
        if db.query(PromptTemplate).filter(PromptTemplate.name == name).first():
            continue
        db.add(
            PromptTemplate(
                name=name,
                version=version,
                category=category,
                content=content,
                eval_score=eval_score,
                status="active",
            )
        )
        created = True
    if created:
        db.commit()


def seed(db: Session) -> None:
    seed_users(db)
    if db.query(Merchant).count() == 0:
        _seed_demo(db)
    seed_knowledge(db)
    seed_reviews(db)
    seed_prompts(db)
