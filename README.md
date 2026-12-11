# 研选社 · AI 内容生产与运营系统

三创赛 AI 电商赛道的全栈 MVP：一个给团队自用的商家内容生产后台。商家、商品、评论洞察、脚本生成、直播切片、发布数据与周报在同一套系统里。

当前版本是**可运行的演示版**：前端 Vue 3，后端 FastAPI，SQLite 存数据，AI 能力用 mock provider 模拟（接口形状与真实 LLM 流水线一致，方便后续替换）。

## 目录

```
backend/                 FastAPI 服务
  app/
    main.py              应用入口、CORS、启动建表与 seed
    models.py            SQLAlchemy 模型
    schemas.py           请求体
    serializers.py       响应序列化
    seed.py              演示数据
    services/ai.py       Mock AI：诊断、洞察、脚本、切片、周报
    routers/             dashboard / merchants / insights / contents / live / reports / system
  data/                  SQLite 数据库（首次启动生成）
frontend/                Vue 3 + Vite + ECharts
  src/
    views/               登录、总览、商家、商家详情、洞察、工作台、切片、周报、设置
    components/          AppShell、PageHeader、StatCard、EChart
    auth.ts              Token / 用户本地存储
    styles.css           Hierarchy-first 设计系统
  scripts/ui-check.mjs   Playwright 冒烟测试（自动登录）
docs/                    项目计划书、系统设计书、UI 截图
```

## 运行

### 1. 后端

```bash
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API 文档：http://127.0.0.1:8000/docs
- 健康检查：http://127.0.0.1:8000/api/health
- 首次启动会自动建表并写入 3 家商家、商品、洞察、内容、指标和直播切片。

重置演示数据：

```bash
# 停掉后端后删除数据库，再启动
rm backend/data/yanxuan.db
```

### 2. 前端

```bash
cd frontend
npm install
npm run dev
```

打开 http://127.0.0.1:5173 。Vite 已配置 `/api` 代理到 `127.0.0.1:8000`。

生产构建：

```bash
npm run build
```

## 登录

演示账号：

| 账号 | 密码 | 角色 |
|---|---|---|
| `admin` | `yanxuan2026` | 项目负责人 / 管理员 |
| `operator` | `operator2026` | 商家运营 / 运营 |

登录页：http://127.0.0.1:5173/login

- 前端路由守卫：未登录跳 `/login`，登录后回到原页面；
- 后端 Bearer Token：除 `/api/auth/login` 和 `/api/health` 外，`/api/*` 均需登录；
- Token 使用 HMAC-SHA256 签名，默认 24 小时有效；`AUTH_SECRET` 环境变量可覆盖密钥；
- 右侧栏底部显示当前用户，可退出登录。

## 页面

| 路由 | 页面 | 主要交互 |
|---|---|---|
| `/login` | 登录 | 账号密码登录、演示账号一键填入 |
| `/` | 总览 | KPI、7 天 GMV/播放、内容流水线、TOP 内容 |
| `/merchants` | 商家 | 搜索、新增商家、进入详情 |
| `/merchants/:id` | 商家详情 | 五维诊断、AI 诊断建议、商品、洞察、内容 |
| `/insights` | 评论洞察 | 切换商家/商品、运行 AI 洞察、按人群/痛点/卖点筛选 |
| `/workbench` | 内容工作台 | 选商家/商品/目标、生成 3 版脚本、采纳进入待审 |
| `/live-console` | 直播中控 | 实时在线/点击/成交、当前讲解、排品、话术、弹幕、切片候选 |
| `/live` | 直播切片 | 场次列表、重新切片、采纳/拒绝候选片段 |
| `/reports` | 周报 | 商家筛选、GMV 对比、AI 总结、TOP 内容 |
| `/settings` | 系统设置 | 模型、提示词版本、数据源、成本上限 |

## AI 能力（当前为 mock）

`backend/app/services/ai.py` 里是确定性的演示输出，路由器调用方式与真实实现一致：

- `diagnose_merchant`：五维诊断 + 建议；
- `analyze_reviews`：人群/痛点/卖点/角度 + 原话证据；
- `generate_scripts`：3 版脚本（痛点/反差/场景），带证据、置信度、成本；
- `process_live_session`：8 条切片候选 + 打分理由；
- `weekly_summary`：周报总结与下一步动作。

替换真实模型时，保持这些函数返回结构不变，接入 LiteLLM / RAG / Whisper 即可。前端已经把「AI 生成」、置信度、依据、成本、模型版本作为固定字段展示。

## 设计系统

**品牌层（登录、商家、工作台、周报）**：Hierarchy-first Editorial，每页只保留一个视觉焦点。

- 焦点：每页一个蓝色主指标块（GMV / 洞察数 / 周 GMV），其余指标退到白底中性列，只有一个主操作按钮；
- 色彩：暖灰画布 `#f6f6f3`、白卡 `#ffffff`、墨黑 `#0f1115`、唯一强调色电蓝 `#1f4bff`；状态色（绿/琥珀/红）只用于小圆点和小标签；
- 排版：页标题 40px 左右、字重 700；焦点值 40–56px；区块标题 17px；标签用等宽小写；正文 13.5px；所有数字等宽对齐；
- 布局：12 栏；顶部焦点带（主指标 + 2–5 个次级指标），下文用「主内容 8 栏 + 侧栏 4 栏」；表格、图表、清单不再统一装进同款卡片；
- 边界：1px 细线、8–16px 圆角、无投影；强调只靠蓝色块和字号对比，不靠堆颜色。

**直播中控（`/live-console`）**：主播视角的浅色直播台，橙色 on-air 头图。

- 顶部满幅橙色播放条：LIVE、已播时长、在线人数、直播 GMV、成交订单；
- 系统提醒横条：违规词、库存、异常等主播不可控事件，放在第一屏；
- 主区只回答两个问题：**现在该说什么**（当前时间段话术 + 本段剩余时间）和 **当前商品卖点**；
- 右栏话术时间轴：按时段列出整场脚本，当前段高亮，后续段落可直接预览；
- 弹幕、切片候选、排品表移出该页：弹幕看平台，切片去 `/live`，中控只留主播需要的信息。

## 测试

```bash
# 类型检查 + 生产构建
cd frontend && npm run build

# 冒烟测试（需同时启动前后端）
cd frontend && node scripts/ui-check.mjs
```

冒烟测试会检查：生成 3 版脚本、采纳入库、运行洞察、重新切片，并收集浏览器 console 错误。

## 当前边界

- 登录是演示账号 + 前端路由守卫 + 后端 Token，未接学校/企业统一认证和角色级权限；密码为明文演示配置，正式版需哈希存储；
- SQLite 单机，未接 PostgreSQL/Redis/Celery；
- AI 是 mock，未接真实模型与平台 API；
- 发布、指标导入是演示数据，未接抖音/抖店开放平台。

## 下一步

1. 把 `services/ai.py` 替换为真实 LLM + RAG，保留返回结构；
2. 迁移 PostgreSQL，加入 JWT/RBAC、商家级数据隔离；
3. 接入抖店/抖音开放平台或 Excel 导入；
4. 把 Celery/Redis 任务队列接上，支持长任务重试；
5. 补单元测试、接口测试和 AI 评测集。
