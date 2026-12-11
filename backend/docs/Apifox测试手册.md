# 研选社 API · Apifox 测试手册

> 适用版本：`0.1.0-mvp`  
> OpenAPI：`http://127.0.0.1:8000/openapi.json`  
> 文档页：`http://127.0.0.1:8000/docs`  
> 覆盖范围：OpenAPI 中全部 **43 个路径 / 50 个操作**（旧 `/api/*` 兼容接口已设为 `include_in_schema=False`，仍可调用，但不会出现在 Apifox 导入结果中，清单见附录 A）。

---

## 目录

1. [测试前准备](#一测试前准备)
2. [Apifox 导入与环境配置](#二apifox-导入与环境配置)
3. [鉴权、演示账号与通用规则](#三鉴权演示账号与通用规则)
4. [推荐测试顺序](#四推荐测试顺序)
5. [公共数据结构](#五公共数据结构)
6. [接口逐项说明](#六接口逐项说明)
   - 6.1 认证
   - 6.2 经营洞察
   - 6.3 合规质检
   - 6.4 卖点卡
   - 6.5 内容管理
   - 6.6 异步任务
   - 6.7 发布管理
   - 6.8 直播切片
   - 6.9 数据指标
   - 6.10 周报
   - 6.11 系统
   - 6.12 提示词
   - 6.13 评价管理
   - 6.14 知识库
7. [附录 A：不在 Apifox 中展示的旧接口](#附录-a不在-apifox-中展示的旧接口)
8. [附录 B：常见问题与排错](#附录-b常见问题与排错)

---

## 一、测试前准备

### 1.1 启动后端

在 `backend` 目录执行：

```bash
cd "E:/三创赛实战赛/e-commerce/backend"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

启动成功后先验证：

```http
GET http://127.0.0.1:8000/api/health
```

期望：

```json
{"status": "ok", "service": "yanxuan-api", "version": "0.1.0-mvp"}
```

### 1.2 本地数据库与演示数据

当前本地使用 SQLite：`backend/data/yanxuan.db`。服务启动时会：

1. 建表（仅本地演示兜底，正式结构以 Alembic 为准）；
2. 幂等写入 seed 演示数据（商家、商品、评论、知识、洞察、内容、直播、提示词等）。

**测试前建议备份演示库：**

```bash
cp data/yanxuan.db data/yanxuan.before-apifox.db
```

测试会新增内容、任务、直播场次、评论、知识等数据。若想恢复干净演示数据，停止服务后删除 `data/yanxuan.db`，再启动服务，会重新建表并写入 seed 数据。

### 1.3 已确认可用的演示账号

| 用户名 | 密码 | 姓名 | 角色 |
| --- | --- | --- | --- |
| `admin` | `yanxuan2026` | 项目负责人 | 管理员 |
| `operator` | `operator2026` | 商家运营 | 运营 |
| `editor` | `editor2026` | 内容编导 | 编导 |
| `clipper` | `clipper2026` | 视频剪辑 | 剪辑 |
| `host` | `host2026` | 直播主播 | 主播 |

`admin` 默认拥有全部权限。**本手册默认使用 `admin` 登录**，这样所有接口都能串起来测试；需要验证权限时再切换其他账号。

---

## 二、Apifox 导入与环境配置

### 2.1 导入 OpenAPI

1. 打开 Apifox，进入一个项目；
2. 点击「项目设置 / 导入数据」→「OpenAPI / Swagger」；
3. 选择「URL 导入」，填写：

```text
http://127.0.0.1:8000/openapi.json
```

也可以选择「文件导入」，使用仓库内的：

```text
backend/docs/openapi.json
```

4. 格式选择 **OpenAPI 3.1**；
5. 导入方式选择「覆盖」或新建一个干净项目。

**重要：** 如果之前已经导入过旧版 OpenAPI，Apifox 的「合并导入」不会自动删除旧目录，旧的「旧版接口·认证」「旧版接口·工作台」等目录会残留。建议：

- 新建一个 Apifox 项目重新导入；或
- 在旧项目里先删除之前导入的接口目录，再执行「覆盖导入」。

### 2.2 导入后应看到的目录

正确导入后应只有以下 14 个中文目录：

```text
认证
经营洞察
合规质检
卖点卡
内容管理
异步任务
发布管理
直播切片
数据指标
周报
系统
提示词
评价管理
知识库
```

不含任何「旧版接口」字样。旧 `/api/*` 接口仍然可用，只是不再出现在 OpenAPI 中。

### 2.3 新建环境

Apifox 右上角「环境管理」→「新建环境」，名称填「本地开发」，添加变量：

| 变量名 | 初始值 | 说明 |
| --- | --- | --- |
| `baseUrl` | `http://127.0.0.1:8000` | 后端地址，不带尾斜杠 |
| `token` | 空 | 登录后自动写入 |
| `merchantId` | `1` | 棉序家居 |
| `productId` | `2` | 40支纯棉四件套·浅灰 |
| `contentId` | `20` | 当前测试内容，可能随重建库变化 |
| `taskId` | `7` | 当前测试任务，可能随重建库变化 |
| `publishTaskId` | `2` | 当前发布任务 |
| `sessionId` | `1` | 棉序家居直播场次 |
| `clipId` | `17` | 直播切片 |
| `insightId` | `36` | 经营洞察 |
| `reviewId` | `119` | 评论 |
| `knowledgeId` | `19` | 知识条目 |
| `promptId` | `3` | 提示词版本 |

> 固定 ID 只对当前本地库有效。重建数据库后，请先用列表接口获取真实 ID，或在 Apifox 的「后置操作」中自动提取（下文会给出脚本）。

### 2.4 配置 Bearer Token

**方式一：项目根目录统一鉴权（推荐）**

1. 选中 Apifox 项目根目录；
2. 打开「目录设置」→「认证」；
3. 类型选择 `Bearer Token`；
4. Token 填 `{{token}}`。

**方式二：环境变量统一加请求头**

在环境里增加：

| 变量名 | 值 |
| --- | --- |
| `Authorization` | `Bearer {{token}}` |

然后在需要鉴权的请求里引用该 Header。

**方式三：单个请求手动加**

```http
Authorization: Bearer 登录返回的 access_token
```

### 2.5 登录后自动保存 token

打开「认证 → 登录」请求，在「后置操作」→「自定义脚本」中填写：

```javascript
const body = pm.response.json();
pm.test("登录成功", () => {
  pm.response.to.have.status(200);
  pm.expect(body.access_token).to.be.a("string");
});
pm.environment.set("token", body.access_token);
```

之后所有请求都会自动带上 `Authorization: Bearer {{token}}`。

### 2.6 自动提取链式 ID

建议在对应请求的「后置操作」里加：

| 请求 | 脚本 |
| --- | --- |
| 保存脚本 `POST /api/v1/contents` | `pm.environment.set("contentId", pm.response.json().id);` |
| 成片 `POST /api/v1/contents/{{contentId}}/produce` | `pm.environment.set("taskId", pm.response.json().task_id);` |
| 新建直播场次 | `pm.environment.set("sessionId", pm.response.json().id);` |
| 直播切片列表 | `pm.environment.set("clipId", pm.response.json()[0].id);` |
| 创建发布任务 | `pm.environment.set("publishTaskId", pm.response.json().id);` |
| 新增知识 | `c` |
| 新增提示词 | `pm.environment.set("promptId", pm.response.json().prompt.id);` |

---

## 三、鉴权、演示账号与通用规则

### 3.1 权限矩阵

| 角色 | 主要权限 |
| --- | --- |
| `admin` | 全部接口 |
| `operator` | 商家、商品、知识、评论、洞察、卖点卡、周报、指标；内容只读；可创建发布任务 |
| `editor` | 内容、脚本、卖点卡、洞察；可创建发布任务；可操作直播（LIVE_ROLES 包含 editor） |
| `clipper` | 直播场次、切片、切片转内容 |
| `host` | 直播只读、切片复看 |

所有业务查询必须显式带 `merchant_id`，服务端会做商家范围校验。内部角色目前都可访问所有商家，但**传参不能省略 `merchant_id`**。

### 3.2 成功与失败响应格式

**成功响应是业务 JSON 本身，没有再包一层 `code/data`：**

```json
{
  "id": 20,
  "merchant_id": 1,
  "title": "Apifox 测试脚本"
}
```

**失败响应统一为：**

```json
{
  "code": 30001,
  "message": "内容不存在",
  "request_id": "f4f275d798554791bf588e43ff355729",
  "detail": "内容不存在"
}
```

| HTTP | code | 含义 |
| --- | --- | --- |
| 400 | 10001 / 40001 | 参数错误 / 业务规则不满足 |
| 401 | 20001 | 未登录或 token 过期 |
| 403 | 20002 | 当前角色无权限 |
| 404 | 30001 | 对象不存在 |
| 409 | 40001 / 409 | 状态冲突、发布前校验失败、提示词版本重复 |
| 422 | 10001 | Pydantic 参数校验失败，`detail` 是字段错误数组 |
| 500 | 90001 | 未预期异常 |

### 3.3 时间、金额与编码

- 时间统一 UTC，ISO8601；SQLite 返回可能不带 `Z`，按 UTC 理解。
- 金额字段单位是**元**，`gmv` 是浮点数；AI 成本字段单位是**分**（`cost_cents`）。
- 中文直接返回，不做 Unicode 转义。
- 除文件上传外，请求体使用 `application/json`。

---

## 四、推荐测试顺序

按下面顺序测，前后依赖最少，也能覆盖完整业务闭环：

| 步骤 | 接口 | 目的 |
| --- | --- | --- |
| 1 | `POST /api/v1/auth/login` | 拿 token |
| 2 | `GET /api/v1/auth/me` | 验证 token 与角色 |
| 3 | `GET /api/v1/system/info` | 确认模型、提示词、数据源状态 |
| 4 | `GET /api/v1/merchants/1/insights` | 读取现成洞察 |
| 5 | `POST /api/v1/qc/check` | 先用 `text` 测 P0 风险 |
| 6 | `GET /api/v1/merchants/1/selling-points` | 读取卖点卡 |
| 7 | `POST /api/v1/selling-points/generate` | 重新生成卖点卡 |
| 8 | `POST /api/v1/contents/generate` | 生成 3 版脚本 |
| 9 | `POST /api/v1/contents` | 保存一版为 review |
| 10 | `GET /api/v1/contents/{id}` | 查看详情 |
| 11 | `PATCH /api/v1/contents/{id}/script` | 人工改稿 |
| 12 | `PATCH /api/v1/contents/{id}/status` | 改为 ready |
| 13 | `POST /api/v1/contents/{id}/produce` | 投递成片任务，拿 202 |
| 14 | `GET /api/v1/tasks/{task_id}` | 轮询到 succeeded |
| 15 | `POST /api/v1/contents/{id}/feedback` | 记录采纳 |
| 16 | `POST /api/v1/publish/tasks` | 创建发布任务（幂等） |
| 17 | `PATCH /api/v1/publish/tasks/{id}` | 回填 running / succeeded |
| 18 | `GET /api/v1/live/sessions?merchant_id=1` | 读取直播场次 |
| 19 | `POST /api/v1/live/sessions` | 新建直播场次 |
| 20 | `POST /api/v1/live/sessions/{id}/process` | 异步切片，拿 202 |
| 21 | `GET /api/v1/live/sessions/{id}/clips` | 拿切片 ID |
| 22 | `PATCH /api/v1/live/clips/{id}` | 采纳切片 |
| 23 | `POST /api/v1/live/clips/{id}/to-content` | 切片转草稿 |
| 24 | `POST /api/v1/metrics/import` | 导入指标 |
| 25 | `GET /api/v1/metrics/summary` | 汇总验证 |
| 26 | `POST /api/v1/reports/weekly/generate` | 生成周报 |
| 27 | `GET /api/v1/reports/weekly` | 读取已保存周报 |
| 28 | `GET /api/v1/system/prompts` | 读取提示词 |
| 29 | `POST /api/v1/system/prompts` | 新增测试版本 |
| 30 | `PATCH /api/v1/system/prompts/{id}` | 停用测试版本 |
| 31 | `POST /api/v1/reviews/import` | 导入评论 |
| 32 | `GET /api/v1/merchants/1/reviews` | 查评论 ID |
| 33 | `DELETE /api/v1/reviews/{id}` | 删除测试评论 |
| 34 | `POST /api/v1/merchants/1/knowledge` | 新增知识 |
| 35 | `PATCH /api/v1/knowledge/{id}` | 更新知识 |
| 36 | `GET /api/v1/merchants/1/knowledge/search` | 检索验证 |
| 37 | `DELETE /api/v1/knowledge/{id}` | 删除测试知识 |
| 38 | `POST /api/v1/merchants/1/knowledge/import` | 批量导入 |
| 39 | `GET /api/v1/system/costs` | AI 成本 |
| 40 | `GET /api/v1/audit-logs` | 审计记录（仅 admin） |

> 经营洞察分析会**替换**同一商家（同商品）范围内已有洞察，属于破坏性操作。建议用 `merchant_id=3`、`product_id=6` 测试，不要直接对 `merchant_id=1` 反复分析。

---

## 五、公共数据结构

### 5.1 ScriptScene（脚本分镜）

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `range` | string | 是 | 1–30 字符 | 时间范围，如 `0-3s` |
| `visual` | string | 是 | 至少 1 字符 | 画面描述 |
| `voiceover` | string | 是 | 至少 1 字符 | 口播文案 |

```json
{"range": "0-3s", "visual": "商品近景 + 字幕钩子", "voiceover": "199 元的四件套，到底值不值？"}
```

### 5.2 ScriptVariant（一版完整脚本）

| 字段 | 类型 | 必填 | 默认/约束 | 说明 |
| --- | --- | --- | --- | --- |
| `label` | string | 是 | 1–40 字符 | 版本标签，如 `A / 痛点型` |
| `hook` | string | 是 | 1–255 字符 | 前 3 秒钩子 |
| `angle` | string | 是 | 1–120 字符 | 切入角度 |
| `scenes` | ScriptScene[] | 是 | 1–12 条 | 分镜 |
| `duration` | int | 否 | 默认 30，5–180 | 时长秒 |
| `tone` | string | 否 | 默认「真实、克制、不夸张」 | 语气 |
| `objective` | string | 否 | 默认「卖点种草」 | 目标 |
| `selling_points` | string[] | 否 | 默认 `[]` | 使用的卖点 |
| `evidence` | string[] | 否 | 默认 `[]` | 证据原文 |
| `confidence` | string | 否 | `高/中/低`，默认 `中` | 置信度 |
| `cost_cents` | int | 否 | ≥0，默认 0 | AI 成本（分） |
| `ai_generated` | bool | 否 | 默认 `true` | 是否 AI 生成 |
| `model` | string | 是 | 1–80 字符 | 模型标识 |
| `prompt_version` | string | 是 | 1–40 字符 | 提示词版本 |
| `input_refs` | EvidenceRef[] | 否 | 默认 `[]` | 证据引用 |
| `qc` | object/null | 否 | — | 质检结果 |
| `latency_ms` | int/null | 否 | ≥0 | 耗时毫秒 |

EvidenceRef：

```json
{"type": "knowledge", "id": 2}
```

`type` 只能是 `knowledge` / `review`，`id` ≥1。

### 5.3 ContentObject（内容对象）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 内容 ID |
| `merchant_id` | int | 商家 ID |
| `product_id` | int/null | 商品 ID |
| `title` | string | 标题 |
| `content_type` | string | `video` / `note` |
| `hook` | string | 钩子 |
| `status` | string | `draft` / `review` / `ready` / `published` |
| `script` | object | ScriptVariant |
| `evidence` | string[] | 证据 |
| `confidence` | string | `高/中/低` |
| `ai_generated` | bool | 是否 AI 生成 |
| `ai_label` | bool | 是否已打 AI 标识 |
| `qc` | object/null | 质检结果 |
| `cost_cents` | int | AI 成本（分） |
| `model_version` | string | 模型 |
| `prompt_version` | string | 提示词版本 |
| `input_refs` | object[] | 证据引用 |
| `latency_ms` | int/null | AI 耗时 |
| `human_edit_ratio` | number/null | 人工修改比例 |
| `reject_reason` | string/null | 拒绝原因 |
| `asset_urls` | object | 封面、音频、视频等 |
| `created_at` | string | 创建时间 |
| `published_at` | string/null | 发布时间 |

列表接口会额外返回 `merchant_name`。

### 5.4 TaskObject（异步任务）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 任务 ID |
| `type` | string | `media_produce` / `live_process` |
| `status` | string | `queued` / `running` / `succeeded` / `failed` |
| `payload` | object | 任务入参，如 `{"content_id": 20}` |
| `result` | object/null | 成功产物 |
| `error` | string/null | 失败原因 |
| `attempts` | int | 已尝试次数 |
| `max_attempts` | int | 最大次数，默认 3 |
| `merchant_id` | int | 商家 |
| `created_by` | int | 创建人 |
| `started_at` | string/null | 开始时间 |
| `finished_at` | string/null | 结束时间 |
| `created_at` | string | 创建时间 |

### 5.5 PublishTaskObject（发布任务）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 发布任务 ID |
| `content_id` | int | 内容 ID |
| `merchant_id` | int | 商家 ID |
| `account` | string | 发布账号 |
| `mode` | string | `L0` / `L1` / `L2` |
| `scheduled_at` | string/null | 计划发布时间 |
| `published_at` | string/null | 实际发布时间 |
| `platform_video_id` | string/null | 平台视频 ID |
| `filing_id` | string/null | 备案 ID |
| `ai_label_text` | string | AI 标识文案 |
| `status` | string | `pending` / `running` / `succeeded` / `failed` |
| `error` | string/null | 错误 |
| `idempotency_key` | string/null | 幂等键 |
| `created_at` | string | 创建时间 |

### 5.6 InsightObject（经营洞察）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 洞察 ID |
| `merchant_id` | int | 商家 |
| `product_id` | int/null | 商品；null 表示商家级 |
| `kind` / `type` | string | `persona` / `pain` / `selling_point` / `angle` |
| `title` | string | 结论标题 |
| `detail` | string | 说明 |
| `evidence` | string | 多条原话，换行分隔 |
| `confidence` | string | `高/中/低` |
| `source_count` | int | 支撑评论数 |
| `payload` | object | 类型专属数据 |
| `input_refs` | int[] | 评论 ID |
| `model_version` | string | 模型 |
| `prompt_version` | string | 提示词版本 |
| `cost_cents` | int/null | 成本 |
| `latency_ms` | int/null | 耗时 |
| `created_at` | string | 创建时间 |

### 5.7 SellingPointObject（卖点卡）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 卖点卡 ID |
| `merchant_id` | int | 商家 |
| `product_id` | int/null | 商品 |
| `point` | string | 卖点 |
| `persona` | string/null | 人群 |
| `scene` | string/null | 场景 |
| `proof` | string/null | 证明 |
| `evidence_refs` | object[] | 证据引用 |
| `source_insight_id` | int/null | 来源洞察 |
| `reuse_count` | int | 复用次数 |
| `status` | string | `active` / `deleted` |
| `created_at` | string | 创建时间 |

### 5.8 ReviewObject / KnowledgeObject / LiveSessionObject / ClipObject / PromptObject

**ReviewObject**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 评论 ID |
| `merchant_id` | int | 商家 |
| `product_id` | int/null | 商品 |
| `text` | string | 已清洗、脱敏的评论 |
| `rating` | int/null | 1–5 |
| `source` | string | 来源 |
| `source_id` | string/null | 来源侧 ID |
| `sentiment` | string/null | `positive/neutral/negative` |
| `is_clean` | bool | 是否已清洗 |
| `created_at` | string | 创建时间 |

**KnowledgeObject**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 知识 ID |
| `merchant_id` | int | 商家 |
| `type` | string | 9 种类型之一 |
| `title` | string | 标题 |
| `content` | string | 正文 |
| `source` | string | 来源 |
| `version` | int | 版本，正文变更 +1 |
| `embedding_model` | string | 向量模型 |
| `status` | string | `active` 等 |
| `reuse_count` | int | 复用次数 |
| `created_at` | string | 创建时间 |

**LiveSessionObject**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 场次 ID |
| `merchant_id` | int | 商家 |
| `title` | string | 标题 |
| `started_at` | string | 开始时间 |
| `duration_min` | int | 分钟 |
| `duration_s` | int | 秒 |
| `status` | string | `recorded` / `done` 等 |
| `clip_count` | int | 切片数 |
| `store_id` | int/null | 店铺 ID |
| `recording_url` | string | 录像地址 |
| `asr_status` | string | `pending/done/...` |
| `summary` | string/null | 场次摘要 |

列表接口额外返回 `merchant_name`。

**ClipObject**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 切片 ID |
| `session_id` | int | 场次 |
| `start_ms` / `end_ms` | int | 起止毫秒 |
| `score` | int | 评分 |
| `reason` | string | 打分理由或人工拒绝原因 |
| `status` | string | `candidate/approved/rejected` |
| `product_id` | int/null | 关联商品 |
| `content_id` | int/null | 转内容后的内容 ID |
| `transcript` | string | 转写文本 |
| `duration_s` | int | 时长秒 |

**PromptObject**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 提示词 ID |
| `name` | string | 名称 |
| `version` | int | 版本号 |
| `category` | string | 分类 |
| `content` | string | 提示词正文 |
| `eval_score` | number/null | 0–1 |
| `status` | string | `active/inactive` |
| `created_at` | string | 创建时间 |

---

## 六、接口逐项说明

## 6.1 认证

### 1. `POST /api/v1/auth/login` 登录

权限：公开。

**请求体**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `username` | string | 是 | 用户名 |
| `password` | string | 是 | 密码 |

```json
{"username": "admin", "password": "yanxuan2026"}
```

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `access_token` | string | JWT |
| `token_type` | string | 固定 `bearer` |
| `user.username` | string | 用户名 |
| `user.name` | string | 姓名 |
| `user.role` | string | 中文角色名 |

```json
{
  "access_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "user": {"username": "admin", "name": "项目负责人", "role": "管理员"}
}
```

**失败**

- 401 / 20001：账号或密码不正确。
- 422 / 10001：缺少字段。

**Apifox 后置操作**：见 2.5，把 `access_token` 写入 `{{token}}`。

### 2. `GET /api/v1/auth/me` 当前用户

权限：任意已登录角色。

请求：无参数。

**成功 200**

```json
{"username": "admin", "name": "项目负责人", "role": "管理员"}
```

**失败**：401 / 20001。

---

## 6.2 经营洞察

### 3. `GET /api/v1/merchants/{merchant_id}/insights` 商家洞察列表

权限：任意已登录角色。

**路径参数**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `merchant_id` | int | 是 | 商家 ID |

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `kind` | string | 否 | `persona` / `pain` / `selling_point` / `angle` |
| `product_id` | int | 否 | 商品 ID |

示例：

```text
GET {{baseUrl}}/api/v1/merchants/1/insights?kind=pain
```

**成功 200**

```json
{"total": 36, "items": [{"id": 36, "kind": "angle", "title": "面料柔软亲肤：3 秒对比镜头"}]}
```

字段：`total` 数量；`items` 为 InsightObject 数组。

**失败**：400 / 10001 不支持的类型；404 / 30001 商家不存在。

### 4. `POST /api/v1/insights/analyze` 评论洞察分析

权限：`operator` / `editor`（admin 也可）。

> **破坏性说明**：会先删除同一 `merchant_id`（若传 `product_id` 则同商品）范围内已有洞察，再写入新结果。反复调用不是叠加。建议用 `merchant_id=3, product_id=6` 测试。

**请求体**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `merchant_id` | int | 是 | 商家 ID |
| `product_id` | int/null | 否 | 商品 ID；null 表示商家级 |

```json
{"merchant_id": 3, "product_id": 6}
```

**成功 200（字段较多，按组列出）**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `merchant_id` | int | 商家 |
| `product_id` | int/null | 商品 |
| `personas` | object[] | 人群：`{name, traits[], quotes[]}` |
| `pains` | object[] | 痛点：`{text, quotes[]}` |
| `selling_points` | object[] | 卖点：`{point, evidence, persona, angle, quotes[]}` |
| `angles` | object[] | 角度：`{title, detail, persona, quotes[]}` |
| `coverage.reviews` | int | 参与分析的有效评论数 |
| `coverage.clusters` | int | 聚类数 |
| `model_version` | string | 模型 |
| `prompt_version` | string | 提示词版本 |
| `input_refs` | int[] | 评论 ID |
| `cost_cents` | int | 成本（分） |
| `latency_ms` | int | 耗时 |
| `count` | int | 写入洞察条数 |
| `items` | InsightObject[] | 写入后的洞察列表 |

**失败**

- 422 / 40001：有效评论少于 5 条，`message=资料不足：有效评论少于 5 条`。
- 404 / 30001：商家或商品不存在。
- 400 / 10001：商品不属于该商家。

### 5. `PATCH /api/v1/insights/{insight_id}` 编辑 / 合并 / 拆分洞察

权限：`operator` / `editor`。

**路径参数**

| 字段 | 类型 | 必填 |
| --- | --- | --- |
| `insight_id` | int | 是 |

**请求体（按 action 取用）**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `action` | string | 否 | `edit`（默认）/ `merge` / `split` |
| `kind` | string | 否 | `persona/pain/selling_point/angle` |
| `title` | string | 否 | 1–160 字符 |
| `detail` | string | 否 | 说明 |
| `evidence` | string[]/string | 否 | 原话 |
| `confidence` | string | 否 | `高/中/低` |
| `merge_ids` | int[] | merge 时必填 | 要并入当前洞察的 ID |
| `split_items` | object[] | split 时必填 | `{title, detail, evidence}` |

示例（编辑）：

```json
{"action": "edit", "title": "Apifox 修改后的洞察标题", "confidence": "高", "evidence": ["给父母买的，尺寸合适"]}
```

示例（合并）：

```json
{"action": "merge", "merge_ids": [37, 38]}
```

示例（拆分）：

```json
{"action": "split", "split_items": [{"title": "结论 A"}, {"title": "结论 B"}]}
```

**成功 200**：InsightObject。

**失败**

- 400 / 10001：`merge_ids` 为空、`split_items` 为空。
- 400 / 40001：合并了不同类型或不同商品的洞察。
- 404 / 30001：洞察不存在。

---

## 6.3 合规质检

### 6. `POST /api/v1/qc/check` 内容合规质检

权限：任意已登录角色（传 `content_id` 时还会校验商家）。

**请求体（`text` 与 `content_id` 必须二选一）**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `text` | string | 二选一 | 直接检查文案，不落库 |
| `content_id` | int | 二选一 | 检查已保存内容的标题、钩子、脚本，并写回 `Content.qc` |

示例：

```json
{"text": "全网最低价，199 元到手，绝对不掉色"}
```

```json
{"content_id": 20}
```

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `passed` | bool | 是否通过（无 P0） |
| `risks` | object[] | 风险列表 |
| `version` | string | 规则版本 |
| `checked_at` | string | 检查时间 |
| `content_id` | int | 仅 `content_id` 模式返回 |

风险对象：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `level` | string | `P0`（阻断发布）/ `P1`（提示） |
| `rule` | string | 规则名，如 `absolute_terms`、`price_claims`、`ai_label` |
| `excerpt` | string | 命中片段 |
| `suggestion` | string | 修改建议 |

示例：

```json
{
  "passed": false,
  "risks": [
    {"level": "P0", "rule": "absolute_terms", "excerpt": "全网最低价", "suggestion": "删除绝对化用语"}
  ],
  "version": "compliance.v1",
  "checked_at": "2026-12-10T09:20:15+00:00"
}
```

**失败**：400 / 10001 同时传或都不传；404 / 30001 内容不存在。

---

## 6.4 卖点卡

### 7. `POST /api/v1/selling-points/generate` 生成卖点卡

权限：`operator` / `editor`。

**请求体**

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `merchant_id` | int | 是 | ≥1 | 商家 |
| `product_id` | int/null | 否 | ≥1 | 商品；不传则商家级 |

```json
{"merchant_id": 1, "product_id": 2}
```

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `merchant` | object | `{id, name}` |
| `product` | object/null | 商品对象 |
| `merchant_id` / `product_id` | int | 入参回显 |
| `generated` | int | 生成数量 |
| `cards` | object[] | SellingPointObject + `confidence` |
| `model` | string | 模型 |
| `prompt_version` | string | 提示词版本 |
| `latency_ms` | int | 耗时 |
| `cost_cents` | int | 成本 |
| `message` | string | 成功为空串；证据不足为「资料不足」 |

**规则**：每张卡必须有真实证据引用，无证据的卡会被丢弃；完全无证据时不调用模型，直接返回 `generated=0, message=资料不足`。

### 8. `GET /api/v1/merchants/{merchant_id}/selling-points` 卖点卡列表

权限：任意已登录角色。

**路径参数**：`merchant_id` int 必填。

**Query**

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `product_id` | int | 否 | — | 商品筛选 |
| `include_deleted` | bool | 否 | `false` | 是否包含软删除 |

**成功 200**：SellingPointObject 数组。

**失败**：404 / 30001 商家不存在。

### 9. `PATCH /api/v1/selling-points/{selling_point_id}` 更新卖点卡

权限：`operator` / `editor`。

**路径参数**：`selling_point_id` int 必填。

**请求体（全部可选，只更新传入字段）**

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `point` | string | 1–255 字符 |
| `persona` | string | ≤120 字符 |
| `scene` | string | ≤120 字符 |
| `proof` | string | — |
| `status` | string | `active` / `deleted` |

```json
{"point": "A 类母婴级面料", "persona": "新手妈妈", "status": "active"}
```

**成功 200**：更新后的 SellingPointObject。

**失败**：404 / 30001；400 / 10001 `point` 为空。

### 10. `DELETE /api/v1/selling-points/{selling_point_id}` 删除卖点卡

权限：`operator` / `editor`。

**路径参数**：`selling_point_id` int 必填。

**成功 200**：SellingPointObject，`status=deleted`。这是软删除，保留历史追溯。

**失败**：404 / 30001 卖点卡不存在或已删除。

---

## 6.5 内容管理

### 11. `POST /api/v1/contents/generate` 生成 3 版脚本

权限：`editor`。

**请求体**

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `merchant_id` | int | 是 | — | 商家 |
| `product_id` | int/null | 否 | — | 商品；不传取商家第一个商品 |
| `objective` | string | 否 | `卖点种草` | 目标 |
| `tone` | string | 否 | `真实、克制、不夸张` | 语气 |
| `duration` | int | 否 | `30` | 时长秒 |

```json
{"merchant_id": 1, "product_id": 2, "objective": "卖点种草", "tone": "真实、克制、不夸张", "duration": 30}
```

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `merchant` | object | `{id, name}` |
| `product` | object | 商品对象 |
| `variants` | ScriptVariant[] | 固定 3 版 |
| `model` | string | 模型 |
| `prompt_version` | string | 提示词版本 |
| `latency_ms` | int | 耗时 |
| `cost_cents` | int | 成本 |
| `input_refs` | EvidenceRef[] | 证据引用 |
| `selling_point_ids` | int[] | 使用的卖点卡 ID |

**失败**：403 / 20002 非 editor；404 / 30001 商家不存在；400 / 10001 商家无商品。

### 12. `POST /api/v1/contents` 保存采纳的脚本

权限：`editor`。

**请求体**

| 字段 | 类型 | 必填 | 默认/约束 | 说明 |
| --- | --- | --- | --- | --- |
| `merchant_id` | int | 是 | ≥1 | 商家 |
| `product_id` | int/null | 否 | ≥1 | 商品 |
| `title` | string | 否 | 默认空，≤200 | 标题 |
| `content_type` | string | 否 | `video`，可选 `note` | 类型 |
| `variant` | ScriptVariant | 是 | — | 选中的脚本 |

```json
{
  "merchant_id": 1,
  "product_id": 2,
  "title": "199 元四件套值不值",
  "content_type": "video",
  "variant": {
    "label": "A / 痛点型",
    "hook": "199 元的四件套，到底值不值？",
    "angle": "痛点开场 → 证据对比 → 商品卡",
    "scenes": [
      {"range": "0-3s", "visual": "商品近景", "voiceover": "199 元的四件套，到底值不值？"}
    ],
    "duration": 30,
    "tone": "真实、克制、不夸张",
    "objective": "卖点种草",
    "selling_points": ["40支纯棉"],
    "evidence": ["面料摸起来很柔软"],
    "confidence": "中",
    "cost_cents": 2,
    "ai_generated": true,
    "model": "mock-llm-v1",
    "prompt_version": "script.v1",
    "input_refs": [{"type": "knowledge", "id": 2}],
    "qc": null,
    "latency_ms": 8
  }
}
```

**成功 200**：ContentObject，初始 `status=review`。

**失败**：403 / 20002；404 / 30001；422 / 10001 字段校验失败。

### 13. `GET /api/v1/contents` 内容列表

权限：任意已登录角色。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `merchant_id` | int | 否 | 不传则查全部可见商家 |
| `status` | string | 否 | `draft/review/ready/published` |

**成功 200**：ContentObject 数组，每项额外带 `merchant_name`。

> 该接口不分页；需要按商家过滤时务必传 `merchant_id`。

### 14. `GET /api/v1/contents/{content_id}` 内容详情

权限：任意已登录角色。

**路径参数**：`content_id` int 必填。

**成功 200**：ContentObject，包含 `script`、`qc`、`asset_urls`、AI 追溯字段。

**失败**：404 / 30001。

### 15. `PATCH /api/v1/contents/{content_id}/script` 人工修改脚本

权限：`editor`。

**路径参数**：`content_id` int 必填。

**请求体**

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `script` | ScriptVariant | 是 | — | 修改后的完整脚本 |
| `title` | string/null | 否 | ≤200 | 新标题 |
| `hook` | string/null | 否 | ≤255 | 新钩子 |

```json
{
  "script": {
    "label": "A / 痛点型",
    "hook": "修改后的钩子",
    "angle": "痛点开场 → 证据对比 → 商品卡",
    "scenes": [
      {"range": "0-3s", "visual": "商品近景", "voiceover": "修改后的口播"}
    ],
    "model": "mock-llm-v1",
    "prompt_version": "script.v1"
  },
  "title": "修改后的标题",
  "hook": "修改后的钩子"
}
```

**成功 200**：ContentObject。服务端会：

- 计算 `human_edit_ratio`；
- 清空旧 `qc`；
- 若原状态是 `ready` / `published`，自动退回 `review`。

**失败**：403 / 20002；404 / 30001；422 / 10001。

### 16. `PATCH /api/v1/contents/{content_id}/status` 内容状态流转

权限：`editor`。

**路径参数**：`content_id` int 必填。

**请求体**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `status` | string | 是 | `draft` / `review` / `ready` / `published` |

```json
{"status": "ready"}
```

**成功 200**：ContentObject。

**规则**

- `ready` 会重新质检；存在 P0 时返回 **409 / 40001**，`detail` 是 P0 风险数组；
- `published` 会写入 `published_at`；
- 其他状态直接更新并写审计。

**失败**：400 / 10001 不支持的状态；409 / 40001 质检未通过。

### 17. `POST /api/v1/contents/{content_id}/produce` 内容成片任务

权限：`editor`。

**路径参数**：`content_id` int 必填。

请求体：无。

**成功 202**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `task_id` | int | 任务 ID |
| `task_status` | string | `queued` |
| `content_id` | int | 内容 ID |

```json
{"task_id": 6, "task_status": "queued", "content_id": 20}
```

随后轮询 `GET /api/v1/tasks/{{taskId}}`，成功后 `result.asset_urls` 包含封面、音频、视频；`result.qc` 是成片质检。

**失败**：403 / 20002；404 / 30001。

### 18. `POST /api/v1/contents/{content_id}/feedback` 脚本采纳 / 拒绝

权限：`editor`。

**路径参数**：`content_id` int 必填。

**请求体**

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `accepted` | bool | 是 | — | 是否采纳 |
| `reason` | string | 否 | ≤1000 | 拒绝时必填 |

采纳：

```json
{"accepted": true, "reason": "Apifox 验收通过"}
```

拒绝：

```json
{"accepted": false, "reason": "钩子与目标人群不匹配"}
```

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `content_id` | int | 内容 |
| `accepted` | bool | 采纳结果 |
| `reason` | string | 原因 |
| `sample_id` | int | 写入 `ai_samples` 的样本 ID |
| `status` | string | 当前内容状态 |

**失败**：400 / 10001 拒绝但未填原因；404 / 30001。

---

## 6.6 异步任务

### 19. `GET /api/v1/tasks` 任务列表

权限：任意已登录角色。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `merchant_id` | int | 是 | 商家 ID |
| `status` | string | 否 | `queued/running/succeeded/failed` |

```text
GET {{baseUrl}}/api/v1/tasks?merchant_id=1&status=succeeded
```

**成功 200**：TaskObject 数组，按创建时间倒序。

**失败**：422 / 10001 缺少 `merchant_id`。

### 20. `GET /api/v1/tasks/{task_id}` 任务详情

权限：任意已登录角色。

**路径参数**：`task_id` int 必填。

**成功 200**：TaskObject。

- `media_produce` 成功时：`result.asset_urls`、`result.qc`；
- `live_process` 成功时：`result.clip_ids`、`result.summary`、`result.asr_status`。

**失败**：404 / 30001。

---

## 6.7 发布管理

### 21. `POST /api/v1/publish/tasks` 创建发布任务（幂等）

权限：`editor` / `operator`。

**Header**

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `Idempotency-Key` | 否 | 相同 key 重复请求返回同一任务 |

**请求体**

| 字段 | 类型 | 必填 | 默认/约束 | 说明 |
| --- | --- | --- | --- | --- |
| `content_id` | int | 是 | ≥1 | 内容 |
| `account` | string | 是 | 1–120 | 发布账号 |
| `mode` | string | 否 | `L0`，可选 `L1/L2` | 发布模式 |
| `scheduled_at` | datetime/null | 否 | ISO8601 | 计划发布时间 |
| `ai_label_text` | string | 是 | 1–255 | AI 标识文案 |

```json
{
  "content_id": 20,
  "account": "棉序家居官方号",
  "mode": "L1",
  "scheduled_at": "2026-12-12T10:00:00Z",
  "ai_label_text": "本内容由 AI 辅助生成"
}
```

**成功 200**：PublishTaskObject，`status=pending`。

**发布前必须同时满足**

1. 内容存在且属于当前商家；
2. `content.status == "ready"`；
3. 重新质检通过，无 P0；
4. `ai_label_text` 非空。

**失败**

- 409 / 40001：内容未 ready，或质检有 P0（`detail` 为 P0 风险数组）；
- 400 / 10001：缺少 AI 标识文案；
- 404 / 30001：内容不存在。

### 22. `GET /api/v1/publish/tasks` 发布任务列表

权限：任意已登录角色。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `merchant_id` | int | 是 | 商家 |
| `status` | string | 否 | `pending/running/succeeded/failed` |

**成功 200**：PublishTaskObject 数组。

### 23. `PATCH /api/v1/publish/tasks/{publish_task_id}` 回填发布结果

权限：`editor` / `operator`。

**路径参数**：`publish_task_id` int 必填。

**请求体（全部可选）**

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `platform_video_id` | string/null | ≤100 | 平台视频 ID |
| `filing_id` | string/null | ≤100 | 备案 ID |
| `published_at` | datetime/null | ISO8601 | 实际发布时间 |
| `status` | string/null | `pending/running/succeeded/failed` | 状态 |

```json
{"status": "running", "platform_video_id": "dy-demo-001"}
```

**成功 200**：PublishTaskObject。

**规则**：`status=succeeded` 时，对应内容同步转为 `published` 并写 `published_at`。

**失败**：404 / 30001。

---

## 6.8 直播切片

### 24. `POST /api/v1/live/sessions` 新建直播场次

权限：`clipper` / `operator` / `editor`。

**请求体**

| 字段 | 类型 | 必填 | 默认/约束 | 说明 |
| --- | --- | --- | --- | --- |
| `merchant_id` | int | 是 | ≥1 | 商家 |
| `title` | string | 是 | 1–200 | 场次标题 |
| `started_at` | datetime/null | 否 | ISO8601；不传取当前时间 | 开始时间 |
| `duration_min` | int | 否 | 默认 120，1–1440 | 时长分钟 |
| `recording_url` | string | 否 | 默认空，≤255 | 录像地址 |
| `store_id` | int/null | 否 | ≥1 | 店铺 |

```json
{
  "merchant_id": 1,
  "title": "Apifox 测试直播场次",
  "duration_min": 30,
  "recording_url": "https://cdn.example.com/live/apifox.mp4",
  "store_id": 1
}
```

**成功 200**：LiveSessionObject + `merchant_name`，`status=recorded`，`asr_status=pending`。

### 25. `GET /api/v1/live/sessions` 直播场次列表

权限：任意已登录角色。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `merchant_id` | int | 是 | 商家 |

**成功 200**：LiveSessionObject 数组（含 `merchant_name`），按开始时间倒序。

### 26. `POST /api/v1/live/sessions/{session_id}/process` 异步切片

权限：`clipper` / `operator` / `editor`。

**路径参数**：`session_id` int 必填。

请求体：无。

**成功 202**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `task_id` | int | 任务 ID |
| `task_status` | string | `queued` |
| `session_id` | int | 场次 |

```json
{"task_id": 7, "task_status": "queued", "session_id": 3}
```

轮询 `GET /api/v1/tasks/{{taskId}}`；成功后 `result.clip_ids` 为切片 ID，`result.summary` 是场次摘要。

### 27. `GET /api/v1/live/sessions/{session_id}/clips` 直播切片列表

权限：任意已登录角色。

**路径参数**：`session_id` int 必填。

**成功 200**：ClipObject 数组，按 `score` 降序，同分按 ID 升序。

### 28. `PATCH /api/v1/live/clips/{clip_id}` 人工复看切片

权限：`clipper` / `operator` / `editor` / `host`。

**路径参数**：`clip_id` int 必填。

**请求体**

| 字段 | 类型 | 必填 | 约束 | 说明 |
| --- | --- | --- | --- | --- |
| `status` | string | 是 | `approved` / `rejected` | 复看结果 |
| `reason` | string | 拒绝时必填 | ≤500 | 原因 |

```json
{"status": "approved", "reason": "价格与卖点完整，可直接二创"}
```

**成功 200**：ClipObject。拒绝时原因会写入 `reason` 字段，原打分理由保留在审计快照中。

**失败**：400 / 10001 拒绝未填原因；404 / 30001。

### 29. `POST /api/v1/live/clips/{clip_id}/to-content` 切片转草稿内容

权限：`clipper` / `operator` / `editor`。

**路径参数**：`clip_id` int 必填。

请求体：无。

**前置条件**：切片 `status=approved`。

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| 其余字段 | — | ContentObject |
| `clip_id` | int | 来源切片 |
| `created` | bool | 是否新建；重复调用返回同一内容时为 `false` |

**失败**：409 / 409 仅已采纳切片可转内容；404 / 30001。

---

## 6.9 数据指标

### 30. `POST /api/v1/metrics/import` 导入指标（JSON / CSV / XLSX）

权限：`operator` / `editor`。

**方式一：JSON 数组**

```json
[
  {
    "content_id": 20,
    "window": "24h",
    "captured_at": "2026-12-10T09:00:00Z",
    "plays": 12345,
    "likes": 678,
    "comments": 45,
    "shares": 12,
    "followers_delta": 30,
    "orders": 9,
    "payers": 8,
    "gmv": 1791,
    "link_code": "apifox-lc-001"
  }
]
```

**方式二：JSON 对象**

```json
{
  "merchant_id": 1,
  "source": "douyin",
  "rows": [
    {"content_id": 20, "window": "24h", "captured_at": "2026-12-10T09:00:00Z", "plays": 12345}
  ]
}
```

也支持把数组放在 `items` / `metrics` / `data` 字段中；或直接传单行对象（含 `content_id`、`window` 或 `merchant_id`）。

**方式三：multipart 上传 CSV/XLSX**

| 表单字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | file | 是 | `.csv` / `.xlsx` |
| `merchant_id` | int | 否 | 行内没有商家时使用 |
| `source` | string | 否 | 来源 |

CSV/XLSX 表头支持：`content_id`、`merchant_id`、`window`、`captured_at`、`plays`、`likes`、`comments`、`shares`、`followers_delta`、`orders`、`payers`、`gmv`、`source`、`link_code`、`platform_video_id`、`attribution`。

**单行字段**

| 字段 | 类型 | 必填 | 约束/默认 | 说明 |
| --- | --- | --- | --- | --- |
| `merchant_id` | int | 与 content_id 至少一个 | — | 商家 |
| `content_id` | int | 与 merchant_id 至少一个 | — | 内容；有值时反查商家 |
| `window` | string | 否 | 默认 `24h`，可选 `1h/24h/7d/session` | 统计窗口 |
| `captured_at` | string | 否 | ISO8601；默认当前时间 | 采集时间 |
| `plays` | int | 否 | ≥0，默认 0 | 播放 |
| `likes` | int | 否 | ≥0，默认 0 | 点赞 |
| `comments` | int | 否 | ≥0，默认 0 | 评论 |
| `shares` | int | 否 | ≥0，默认 0 | 分享 |
| `followers_delta` | int | 否 | 可为负，默认 0 | 涨粉 |
| `orders` | int | 否 | ≥0，默认 0 | 订单 |
| `payers` | int | 否 | ≥0，默认 0 | 付款人数 |
| `gmv` | number | 否 | ≥0，默认 0 | 成交额（元） |
| `source` | string | 否 | 默认 `import` | 来源 |
| `link_code` | string | 否 | ≤80 | 归因链接码 |
| `platform_video_id` | string | 否 | ≤100 | 平台视频 ID |
| `attribution` | string | 否 | ≤30 | 手工归因方式 |

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `message` | string | `导入完成` |
| `merchant_id` | int/null | 顶层商家 |
| `rows` | int | 解析行数 |
| `inserted` | int | 新增 |
| `updated` | int | 更新 |
| `attribution` | object | 各归因方式计数 |
| `snapshot_ids` | int[] | 本次写入的快照 ID |

**幂等**：唯一键为 `(merchant_id, content_id, window, captured_at)`，重复导入执行更新。

**失败**：400 / 10001 跨商家、缺少商家、window 非法、内容不属于商家。

### 31. `GET /api/v1/metrics/summary` 指标汇总

权限：任意已登录角色。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `merchant_id` | int | 是 | 商家 |
| `from` | string | 否 | 起始，ISO8601 或 `YYYY-MM-DD` |
| `to` | string | 否 | 结束，日期会补到当天 23:59:59 |

```text
GET {{baseUrl}}/api/v1/metrics/summary?merchant_id=1&from=2026-12-01&to=2026-12-13
```

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `merchant_id` | int | 商家 |
| `merchant_name` | string | 商家名 |
| `from` / `to` | string | 实际时间范围 |
| `count` | int | 快照数 |
| `totals` | object | 汇总指标 |
| `by_content` | object[] | 按内容汇总 |
| `by_merchant` | object[] | 按商家汇总 |
| `by_window` | object[] | 按窗口汇总 |
| `by_attribution` | object | 归因计数 |

`totals` 字段：`snapshots, plays, likes, comments, shares, followers, followers_delta, orders, payers, gmv`。

`by_content` 每项：`content_id, merchant_id, snapshots, plays, likes, comments, shares, followers, followers_delta, orders, payers, gmv, title`。

**失败**：422 / 10001 缺少 `merchant_id`。

---

## 6.10 周报

### 32. `GET /api/v1/reports/weekly` 读取周报

权限：任意已登录角色。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `merchant_id` | int | 是 | 商家 |
| `week_start` | date | 否 | 任意一天，服务端归一到周一 |

```text
GET {{baseUrl}}/api/v1/reports/weekly?merchant_id=1&week_start=2026-12-07
```

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `merchant_id` / `merchant_name` | int/string | 商家 |
| `week_start` / `week_end` | date | 周一/周日 |
| `period` | object | `{start, end}` |
| `period_start` / `period_end` | datetime | 精确边界 |
| `metrics` | object | 播放、点赞、订单、GMV、发布数、场次数、退款等 |
| `top_contents` | object[] | 播放最高内容 |
| `bottom_contents` | object[] | 播放垫底内容 |
| `by_merchant` | object[] | 商家对比与环比 |
| `evidence` | int[] | 内容 ID |
| `summary` | string | 总结 |
| `next_actions` | string[] | 下周动作 |
| `ai` | object | `{generated, model, prompt_version, evidence, confidence, cost_cents, latency_ms}` |
| `summary_source` | string | `llm`（大模型生成）/ `deterministic`（规则文案或 LLM 失败回退） |
| `report_id` | int/null | 周报 ID；实时预览为 `null` |
| `saved` | bool | 是否来自已保存周报 |

`metrics` 字段：`snapshots, plays, likes, comments, shares, followers, orders, payers, gmv, published, contents, sessions, refunds, refund_amount, refund_data_available`。当前模型没有退货数据，`refund_data_available=false`，不能把 `refunds=0` 理解为“无退货”。

`by_merchant` 每项：`id, merchant_id, name, published, plays, likes, orders, gmv, previous_plays, previous_gmv, previous_orders, plays_delta, gmv_delta`。

> 没有已保存周报时返回实时预览，`saved=false`、`report_id=null`、`summary_source=deterministic`，不写库。

### 33. `POST /api/v1/reports/weekly/generate` 生成并保存周报

权限：`operator` / `editor`。

**请求体**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `merchant_id` | int | 是 | 商家 |
| `week_start` | date | 否 | 任意一天，归一到周一 |

```json
{"merchant_id": 1, "week_start": "2026-12-07"}
```

**成功 200**：字段与读取周报一致，`saved=true`，会写 `Report(type=weekly)`。

**规则**：先计算全部数字，再让 LLM 只基于这些数字写总结，避免编造。

---

## 6.11 系统

### 34. `GET /api/v1/system/info` 系统信息（动态）

权限：任意已登录角色。

请求：无参数。

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `product` | string | 产品名 |
| `version` | string | 版本 |
| `env` | string | 环境 |
| `models` | object[] | 模型/提示词信息 |
| `prompt_versions` | object[] | 当前 active 提示词 |
| `data_sources` | object[] | 数据源状态 |
| `limits` | object | AI 日预算与剩余 |

`models` 每项：`task, model, provider, fallback, source, eval_score?`。  
`limits`：`daily_ai_budget_cents, daily_ai_used_cents, daily_ai_remaining_cents, daily_video_budget_cents, max_scripts_per_request`。

### 35. `GET /api/v1/system/costs` AI 成本汇总

权限：`operator`（admin 也可）。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `from` | string | 否 | 起始，ISO8601 或 `YYYY-MM-DD` |
| `to` | string | 否 | 结束 |
| `merchant_id` | int | 否 | 商家 |

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `from` / `to` | string | 实际范围 |
| `merchant_id` | int/null | 商家 |
| `totals` | object | `calls, tokens_in, tokens_out, tokens, cost_cents` |
| `by_task` | object[] | 按任务分组，同上字段 + `task` |
| `by_model` | object[] | 按模型分组，同上字段 + `model` |

### 36. `GET /api/v1/audit-logs` 审计日志查询（仅 admin）

权限：仅 `admin`。

**Query**

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `object_type` | string | 否 | — | 如 `content` / `prompt` / `review` |
| `object_id` | int | 否 | — | 对象 ID |
| `user_id` | int | 否 | — | 操作人 |
| `page` | int | 否 | 1 | 页码 |
| `page_size` | int | 否 | 20 | 1–100 |

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `total` | int | 总数 |
| `page` / `page_size` | int | 分页 |
| `items` | object[] | 审计记录 |

审计记录字段：`id, user_id, username, action, object_type, object_id, before, after, ip, request_id, created_at`。

**失败**：403 / 20002 非 admin。

### 37. `GET /api/health` 健康检查

权限：公开。

```json
{"status": "ok", "service": "yanxuan-api", "version": "0.1.0-mvp"}
```

### 38. `GET /` 服务入口

权限：公开。

```json
{"service": "研选社 API", "docs": "/docs", "health": "/api/health"}
```

---

## 6.12 提示词

### 39. `GET /api/v1/system/prompts` 提示词版本列表

权限：任意已登录角色。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `name` | string | 否 | 名称，如 `script.generate` |
| `category` | string | 否 | 分类 |
| `status` | string | 否 | `active` / `inactive` |

**成功 200**

```json
{"count": 2, "items": [{"id": 4, "name": "script.generate", "version": 5, "status": "active"}]}
```

`items` 为 PromptObject 数组。

### 40. `POST /api/v1/system/prompts` 新增提示词版本

权限：`operator`。

**请求体**

| 字段 | 类型 | 必填 | 默认/约束 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | string | 是 | 1–80 | 名称 |
| `version` | int | 否 | 默认 1，≥1 | 版本 |
| `category` | string | 否 | 默认空，≤40 | 分类 |
| `content` | string | 是 | 至少 1 字符 | 正文 |
| `eval_score` | number/null | 否 | 0–1 | 评分 |

```json
{
  "name": "apifox.demo",
  "version": 1,
  "category": "test",
  "content": "这是 Apifox 测试提示词，禁止用于生产。",
  "eval_score": 0.5
}
```

**成功 201**

```json
{"message": "提示词已创建", "prompt": {"id": 5, "name": "apifox.demo", "version": 1, "status": "active"}}
```

**规则**：同 `name` 的新版本会自动成为唯一 `active` 版本，旧版本自动停用。

**失败**：409 / 409 同名同版本已存在（注意该接口的 `code` 直接返回 409）。

### 41. `PATCH /api/v1/system/prompts/{prompt_id}` 更新提示词版本

权限：`operator`。

**路径参数**：`prompt_id` int 必填。

**请求体（全部可选）**

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `name` | string | 1–80 |
| `version` | int | ≥1 |
| `category` | string | ≤40 |
| `content` | string | 至少 1 字符 |
| `eval_score` | number/null | 0–1 |
| `status` | string | `active` / `inactive` |

```json
{"status": "inactive", "eval_score": 0.55}
```

**成功 200**

```json
{"message": "提示词已更新", "prompt": {"id": 5, "name": "apifox.demo", "version": 1, "status": "inactive"}}
```

**规则**：`status=active` 时自动停用同 `name` 的其他版本。

**失败**：404 / 30001。

---

## 6.13 评价管理

### 42. `POST /api/v1/reviews/import` 导入评论（JSON 或 csv/xlsx）

权限：`operator`。

**方式一：JSON**

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `merchant_id` | int | 是 | — | 商家 |
| `source` | string | 否 | `import` | 来源 |
| `product_id` | int/null | 否 | — | 商品 |
| `items` | object[] | 否 | `[]` | 评论数组；传空数组不会导入任何数据 |

`items` 每项：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `text` | string | 是 | 评论正文 |
| `rating` | int | 否 | 1–5 |
| `source_id` | string | 否 | 来源侧 ID，用于去重 |

```json
{
  "merchant_id": 1,
  "source": "apifox",
  "product_id": 2,
  "items": [
    {"text": "Apifox 测试评论：面料柔软，物流很快，下次还会回购。", "rating": 5, "source_id": "apifox-review-20261210"}
  ]
}
```

**方式二：multipart**

| 表单字段 | 类型 | 必填 |
| --- | --- | --- |
| `merchant_id` | int | 是 |
| `source` | string | 否 |
| `product_id` | int | 否 |
| `file` | csv/xlsx | 是 |

CSV 表头支持：`text/content/评论/评论内容/内容`、`rating/score/评分/星级`、`source_id/id/review_id/评论id`。

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `merchant_id` | int | 商家 |
| `source` | string | 来源 |
| `imported` | int | 导入数 |
| `skipped` | int | 去重跳过数 |
| `errors` | object[] | `{index, error}` |

**规则**：导入时做清洗、脱敏、去重；同商家同来源同文本会跳过。

**失败**：400 / 10001 文件类型、rating、商家或商品不匹配；404 / 30001 商家不存在。

### 43. `GET /api/v1/merchants/{merchant_id}/reviews` 商家评论列表

权限：任意已登录角色。

**路径参数**：`merchant_id` int 必填。

**Query**

| 字段 | 类型 | 必填 | 默认/约束 | 说明 |
| --- | --- | --- | --- | --- |
| `product_id` | int | 否 | — | 商品 |
| `limit` | int | 否 | 20，服务端限制 1–200 | 每页 |
| `offset` | int | 否 | 0，≥0 | 偏移 |

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `total` | int | 总数 |
| `limit` | int | 实际 limit |
| `offset` | int | 实际 offset |
| `items` | ReviewObject[] | 评论 |

**失败**：404 / 30001。

### 44. `DELETE /api/v1/reviews/{review_id}` 删除评论

权限：`operator`。

**路径参数**：`review_id` int 必填。

**成功 200**

```json
{"deleted": 371}
```

**失败**：404 / 30001。

---

## 6.14 知识库

知识类型 `type` 只能是：

```text
product / craft / qualification / faq / compliance / brand / user_language / template / case
```

### 45. `POST /api/v1/merchants/{merchant_id}/knowledge` 新增知识

权限：`operator`。

**路径参数**：`merchant_id` int 必填。

**请求体**

| 字段 | 类型 | 必填 | 默认/约束 | 说明 |
| --- | --- | --- | --- | --- |
| `type` | string | 是 | 1–30，必须是上述 9 类 | 类型 |
| `title` | string | 否 | 默认空，≤200；空时取正文首行 | 标题 |
| `content` | string | 是 | 至少 1 字符 | 正文 |
| `source` | string | 否 | 默认 `manual`，≤80 | 来源 |

```json
{
  "type": "faq",
  "title": "Apifox 测试问答",
  "content": "问：Apifox 测试问题？\n答：这是接口测试写入的知识条目。",
  "source": "apifox"
}
```

**成功 200**：KnowledgeObject，`version=1`，`status=active`，同时生成向量。

**失败**：400 / 10001 类型非法或正文为空；404 / 30001 商家不存在。

### 46. `GET /api/v1/merchants/{merchant_id}/knowledge` 知识列表

权限：任意已登录角色。

**路径参数**：`merchant_id` int 必填。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `type` | string | 否 | 类型 |
| `q` | string | 否 | 标题/正文关键词 |

**成功 200**：KnowledgeObject 数组，最多 200 条，按 ID 倒序。

### 47. `POST /api/v1/merchants/{merchant_id}/knowledge/import` 批量导入

权限：`operator`。

**路径参数**：`merchant_id` int 必填。

**Query**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `type` | string | 否 | 类型；也可放在 JSON body 或表单里 |

**方式一：JSON 对象**

```json
{
  "type": "faq",
  "items": [
    {"title": "掉色吗", "content": "活性印染，首洗浮色属正常。"},
    "纯文本条目也可以"
  ]
}
```

**方式二：JSON 数组**

```json
[
  {"title": "标题 A", "content": "正文 A"},
  "正文 B"
]
```

**方式三：multipart 上传 txt/md**

| 表单字段 | 类型 | 必填 |
| --- | --- | --- |
| `type` | string | 是 |
| `file` | txt/md | 是 |

**方式四：直接 `text/plain` 或 `text/markdown`**

按空行或 Markdown 标题切块，每块一条知识。

**成功 200**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `merchant_id` | int | 商家 |
| `type` | string | 类型 |
| `imported` | int | 导入数 |
| `errors` | object[] | `{index, error}` |

**限制**：单次最多 500 条。

### 48. `GET /api/v1/merchants/{merchant_id}/knowledge/search` 知识混合检索

权限：任意已登录角色。

**路径参数**：`merchant_id` int 必填。

**Query**

| 字段 | 类型 | 必填 | 默认/约束 | 说明 |
| --- | --- | --- | --- | --- |
| `q` | string | 是 | 至少 1 字符 | 检索问题 |
| `top_k` | int | 否 | 5，1–50 | 返回条数 |

```text
GET {{baseUrl}}/api/v1/merchants/1/knowledge/search?q=会不会掉色&top_k=2
```

**成功 200**

```json
[
  {
    "item": {"id": 19, "type": "faq", "title": "棉序家居·会不会掉色"},
    "score": 0.6486,
    "snippet": "问：会不会掉色\n答：活性印染色牢度 4 级以上……"
  }
]
```

`score` 为关键词 0.4 + 余弦相似度 0.6 的混合分，结果强制限定当前商家。

### 49. `PATCH /api/v1/knowledge/{knowledge_id}` 更新知识

权限：`operator`。

**路径参数**：`knowledge_id` int 必填。

**请求体（全部可选）**

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `type` | string | 1–30，必须是 9 类之一 |
| `title` | string | ≤200 |
| `content` | string | 至少 1 字符 |
| `source` | string | ≤80 |
| `status` | string | ≤20 |

```json
{"content": "问：Apifox 测试问题（已更新）？\n答：这是更新后的知识条目。", "source": "apifox"}
```

**成功 200**：KnowledgeObject。

**规则**：`content` 真正变化时 `version + 1` 并重建向量；`type` 变化也会重建向量。

**失败**：400 / 10001 类型非法或正文为空；404 / 30001。

### 50. `DELETE /api/v1/knowledge/{knowledge_id}` 删除知识

权限：`operator`。

**路径参数**：`knowledge_id` int 必填。

**成功 200**

```json
{"deleted": 91}
```

**失败**：404 / 30001。

---

## 附录 A：不在 Apifox 中展示的旧接口

这些接口仍保留用于前端兼容，但已设置 `include_in_schema=False`，所以不会出现在 OpenAPI / Apifox 中。新功能请使用 `/api/v1`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/auth/login` | 旧登录 |
| GET | `/api/auth/me` | 旧当前用户 |
| GET | `/api/dashboard` | 工作台 |
| GET / POST | `/api/merchants` | 商家列表 / 新建 |
| GET | `/api/merchants/{id}` | 商家详情 |
| POST | `/api/merchants/{id}/diagnose` | 商家诊断 |
| GET | `/api/merchants/{id}/insights` | 旧洞察列表 |
| POST | `/api/insights/analyze` | 旧洞察分析 |
| GET / POST | `/api/contents` | 旧内容列表 / 新建 |
| POST | `/api/contents/generate` | 旧脚本生成 |
| GET | `/api/contents/{id}` | 旧内容详情 |
| PATCH | `/api/contents/{id}/status` | 旧状态流转 |
| GET | `/api/live/sessions` | 旧直播列表 |
| GET | `/api/live/sessions/{id}/clips` | 旧切片列表 |
| POST | `/api/live/sessions/{id}/process` | 旧同步切片 |
| GET | `/api/live/sessions/{id}/console` | 直播控制台 |
| PATCH | `/api/live/clips/{id}` | 旧切片更新 |
| GET | `/api/reports/weekly` | 旧周报 |
| GET | `/api/system/info` | 旧系统信息 |

---

## 附录 B：常见问题与排错

### B.1 Apifox 里仍然看到「旧版接口」目录

说明导入的是旧的 OpenAPI 缓存，或 Apifox 做了合并导入。

处理：

1. 确认请求的是 `http://127.0.0.1:8000/openapi.json`，不是旧文件；
2. 新建 Apifox 项目重新导入；
3. 或在旧项目里删除旧目录后覆盖导入。

当前 OpenAPI 应只有 14 个中文目录、43 个路径、50 个操作。

### B.2 所有请求返回 401

- 没配 Bearer Token；
- token 过期（默认 1440 分钟）；
- 登录失败后 `token` 仍为空。

重新执行登录，确认后置脚本已写入 `{{token}}`。

### B.3 返回 403「无权限执行该操作」

当前账号角色不满足接口要求。切到 `admin`，或按接口说明使用对应角色账号。

### B.4 `content_id` 不存在

演示库重建后自增 ID 会变化。先调用列表接口拿真实 ID，或用文中的后置脚本自动写入环境变量。

### B.5 发布任务返回 409

发布前要求：

- 内容 `status=ready`；
- QC 无 P0；
- `ai_label_text` 非空。

先执行 `PATCH /api/v1/contents/{id}/status` 把内容改为 ready，并处理 QC 风险。

### B.6 洞察分析返回 422「资料不足」

参与分析的有效评论少于 5 条。换一个有足够评论的商家/商品，例如 `merchant_id=1, product_id=2`，或先用评论导入接口补数据。

### B.7 文件上传接口在 Apifox 怎么配

- Body 选择 `form-data`；
- `file` 字段类型选 `File`，选择本地 csv/xlsx（评论、指标）或 txt/md（知识）；
- 其余字段填 `merchant_id`、`source`、`product_id`、`type` 等；
- 不要手动设置 `Content-Type`，让 Apifox 自动生成 boundary。

### B.8 时间字段带不带 `Z`

服务端统一按 UTC 处理。请求可以带 `Z` 或 `+00:00`；SQLite 返回可能不带时区后缀，按 UTC 理解即可。

### B.9 AI 接口很慢或成本高

当前默认使用 mock 模型（`mock-llm-v1`、`mock-hash-256`、`mock-asr`、`mock-tts`），本地通常毫秒级返回，成本字段只是演示值。接入真实模型后，成本与耗时会体现在 `cost_cents`、`latency_ms` 和 `/api/v1/system/costs` 中。
