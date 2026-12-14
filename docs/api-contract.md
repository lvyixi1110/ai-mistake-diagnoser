# 诊断服务接口契约（v0.1）

> 状态：**v0.1 定稿（2026-12-14）**。三方已确认：AI 12-13 同意、后端 12-14 同意定稿、前端 12-11 有条件同意并于 12-14 补确认（四项条件已在 §1 / §3 补闭合，过程见 #11）。此后接口不再调整；确需变更时先提 Issue、三方确认后升版本号（不兼容升 `v0.2`），流程见 §5。
> 本契约是前后端解耦的依据：前端可先用本文档中的示例响应做 Mock，后端可实现返回假数据的版本，AI 侧按字段交付。

## 1. 通用约定

| 项 | 约定 |
| --- | --- |
| Base URL | 本地 `http://127.0.0.1:8000`（前端开发期经 Vite 代理访问 `/api`，无需跨域配置） |
| 传输 | HTTPS（生产）/ HTTP（本地），`Content-Type: application/json; charset=utf-8` |
| 字符集 | UTF-8，请求与响应均为 JSON |
| 鉴权 | 一期无账号体系，**不做鉴权**；预留 `X-Client-Id` 头以便后续限流 |
| 超时 | 单次 LLM 调用 30s 超时，超时返回 `504`。一次诊断最多两次串行调用（定位 + 步骤），故服务端**最坏约 61s**；客户端超时应设在 65s，不得低于服务端上限 |
| 幂等 | 同一 `request_id` 在 TTL（默认 10 分钟）内重复提交，返回**完全相同的响应体**，且**不重复调用模型、不重复入库**（先查缓存再决定是否走诊断链路） |

请求方**必须**携带 `request_id`（UUID v4），用于日志追踪与重试去重。

## 2. 错因枚举（唯一权威定义）

错因只允许以下五个值，**不允许新增**。新增类别需提 Issue 并同步修改本文档与标注规范。

| `error_type` | 中文名 | 判定要点 |
| --- | --- | --- |
| `concept_confusion` | 概念混淆 | 用错了定义、定理的适用条件，或把两个相近概念混为一谈 |
| `formula_misuse` | 公式误用 | 公式记错、符号写反、适用前提不满足仍套用 |
| `logic_gap` | 逻辑漏洞 | 推理链条缺失一步、因果倒置、分类讨论不完整 |
| `calculation_slip` | 计算笔误 | 思路与公式正确，仅运算/移项/代入出错 |
| `misreading` | 审题错误 | 漏读条件、误解题意、答非所问 |

判定优先级：**审题错误 > 概念混淆 > 公式误用 > 逻辑漏洞 > 计算笔误**。当多个错因同时成立时，取优先级最高者，并把其余作为 `secondary_types`。

## 3. 诊断接口

### `POST /api/diagnose`

提交一道题与学生的错误解法，返回完整诊断。

#### 请求体

```json
{
  "request_id": "3f2a9c1e-8b44-4a5f-9d21-6c0e7b1a5d33",
  "question": {
    "text": "求函数 f(x)=x^3-3x^2+2 在区间 [-1,4] 上的最大值与最小值。",
    "subject": "math",
    "source": "user_input"
  },
  "student_answer": {
    "text": "f'(x)=3x^2-6x，令 f'(x)=0 得 x=0 或 x=2。f(0)=2，f(2)=-2，所以最大值是 2，最小值是 -2。",
    "final_answer": "最大值 2，最小值 -2"
  },
  "options": {
    "need_similar_questions": true,
    "similar_count": 3
  }
}
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `request_id` | string(uuid) | 是 | 幂等与追踪 |
| `question.text` | string | 是 | 题面原文，1–2000 字 |
| `question.subject` | string | 否 | `math` / `physics` / `chemistry` / `other`，缺省 `other` |
| `question.source` | string | 否 | `user_input` / `dataset:<名称>`，缺省 `user_input` |
| `student_answer.text` | string | 是 | 学生的完整解题过程（**不是只给最终答案**），1–3000 字 |
| `student_answer.final_answer` | string | 否 | 学生给出的最终答案，便于只错在末尾时对比 |
| `options.need_similar_questions` | bool | 否 | 缺省 `true` |
| `options.similar_count` | int | 否 | 1–5，缺省 `3` |

#### 响应体 `200`

```json
{
  "request_id": "3f2a9c1e-8b44-4a5f-9d21-6c0e7b1a5d33",
  "diagnosis_id": "dg_20261204_0001",
  "verdict": {
    "is_correct": false,
    "error_step_no": 3,
    "error_type": "logic_gap",
    "secondary_types": [],
    "summary": "前两步求导与驻点计算正确，第 3 步只比较了两个驻点、漏掉端点 x=4，最大值被算成 2（实际为 18）。"
  },
  "steps": [
    {
      "step_no": 1,
      "student_step": "f'(x)=3x^2-6x",
      "correct_step": "f'(x)=3x^2-6x",
      "status": "ok",
      "difference": null,
      "comment": "求导正确。"
    },
    {
      "step_no": 2,
      "student_step": "令 f'(x)=0，得 x=0 或 x=2（均在 [-1,4] 内）",
      "correct_step": "令 f'(x)=0，得 x=0 或 x=2（均在 [-1,4] 内）",
      "status": "ok",
      "difference": null,
      "comment": "驻点求解正确，且确认了两个驻点都落在区间内。"
    },
    {
      "step_no": 3,
      "student_step": "f(0)=2，f(2)=-2，故最大值 2、最小值 -2",
      "correct_step": "闭区间上求最值需比较驻点与端点：f(0)=2，f(2)=-2，f(-1)=-2，f(4)=18",
      "status": "error",
      "difference": "漏掉区间端点 x=4 处的函数值 f(4)=18，只比较了两个驻点。",
      "comment": "连续函数在闭区间上的最值一定在驻点或端点处取得，本题最大值在端点 x=4 取到。"
    }
  ],
  "knowledge_points": [
    { "code": "CALC-DERIV-EXTREMUM", "name": "导数与函数最值", "confidence": 0.93, "role": "primary" },
    { "code": "CALC-CLOSED-INTERVAL", "name": "闭区间最值定理", "confidence": 0.88, "role": "secondary" }
  ],
  "similar_questions": [
    {
      "text": "求 f(x)=x^3-12x 在 [-3,3] 上的最大值与最小值。",
      "knowledge_point": "CALC-DERIV-EXTREMUM",
      "difficulty": "medium",
      "answer_available": false
    }
  ],
  "meta": {
    "model": "deepseek-flash",
    "latency_ms": 6120,
    "rag_hit_count": 4,
    "prompt_version": "v0.2.2",
    "created_at": "2026-12-04T10:21:33+08:00",
    "fake_mode": false
  }
}
```

| 字段 | 类型 | 必有 | 说明 |
| --- | --- | --- | --- |
| `request_id` | string | 是 | 原样回传 |
| `diagnosis_id` | string | 是 | 服务端生成的诊断记录 ID |
| `verdict.is_correct` | bool | 是 | 学生解法最终是否正确 |
| `verdict.error_step_no` | int \| null | 是 | **首个**出错步骤序号（1-based）；全对时为 `null` |
| `verdict.error_type` | enum \| null | 是 | 见第 2 节；全对时为 `null` |
| `verdict.secondary_types` | enum[] | 是 | 次要错因，可为空数组 |
| `verdict.summary` | string | 是 | 一句话结论，≤120 字 |
| `steps[]` | object[] | 是 | 分步对照。判错时**至少包含首个出错步骤**；判为全对时可为空数组 |
| `steps[].status` | enum | 是 | `ok` / `error` / `uncertain` |
| `steps[].difference` | string \| null | 是 | `status=ok` 时为 `null` |
| `knowledge_points[]` | object[] | 是 | 按 `confidence` 降序，**最多 3 个**（对应 Top-3 命中率指标） |
| `knowledge_points[].role` | enum | 是 | `primary` / `secondary` |
| `similar_questions[]` | object[] | 是 | 数量 = 请求的 `similar_count`；不足时返回实际数量 |
| `meta` | object | 是 | 调试信息，前端**不得**依赖其内容做业务判断 |
| `meta.fake_mode` | bool | 是 | 本条结果是否由演示数据生成。`true` 时前端**必须**挂「假数据模式」提示条；该字段由结果来源决定，与「当前有没有配密钥」无关 |

> **`fake_mode=true` 的文案约束**：演示数据与所提题目**无关**，`verdict.summary` 必须以
> 「**【演示模式·固定示例，与您提交的题目无关】**」开头，报告页同时挂横栏
> （`DiagnosisReport.vue`）。原因是演示当天密钥失效退到假数据模式时，若只标一条黄条而不解释，
> 观众会读成「系统根本没读题」（#102）。`tests/test_contract.py::test_demo_result_is_labeled_fake`
> 锁 `summary` 前缀；横栏这一半目前只能靠 `docs/manual-test.md` 第 10 条手工核对（前端无测试基建，见 #83）。

#### 设计约束（AI 侧必须遵守）

1. **先定位再教学**：`error_step_no` 与 `error_type` 必须先生成，`steps[]` 的讲解不得直接给出完整标准答案作为唯一输出。
2. **知识点受控**：`knowledge_points[].code` 必须来自 `docs/knowledge-points.md` 词表，不允许模型自由编造；词表未覆盖时返回 `code: "UNMAPPED"` 并附 `name`。
3. **相似题不出答案**：一期只返回题目文本，`answer_available` 恒为 `false`（避免又变成给答案的工具）。

### 错误响应

统一结构：

```json
{
  "request_id": "3f2a9c1e-8b44-4a5f-9d21-6c0e7b1a5d33",
  "error": {
    "code": "LLM_TIMEOUT",
    "message": "诊断服务响应超时，请稍后重试。",
    "retryable": true
  }
}
```

> `error.message` 是**给用户看**的文案，前端会原样渲染（`InputView.vue` 的 `{{ error.message }}`）。**不得包含绝对路径、堆栈、上游原始报文、密钥片段**；排查用的详细原因写进服务日志（`ai_exception_handler` 的 `logger.warning` 已带异常原文）。
>
> **当前实化范围（2026-12-14，#69 收口后）**：除 `INTERNAL_ERROR` 外，每个 `AIError` 子类都自带固定文案（`AIError.user_message`）：`RAG_UNAVAILABLE`、`LLM_ERROR`（含 `LLMFormatError`）、`LLM_TIMEOUT`、`RATE_LIMITED`。异常自述（含绝对路径 / 上游报文 / 模型原始输出）只进服务日志。
>
> **唯一有意保留自述的是 `INTERNAL_ERROR`（`LLMConfigError`）**：它写的是「该填哪个环境变量」，是部署者唯一的排障线索，且不含路径 / 密钥 / 上游报文（其中唯一的 URL 是公共示例端点）。这一条不是欠账，是取舍。
>
> 锁在哪：`tests/test_contract.py` 四条用例——① 逐类扫 `AIError` 子类，缺 `user_message` 直接失败（防「以后新加的异常类」重演）；② `LLM_ERROR` 构造带密钥片段与路径的上游报文；③ `LLMFormatError` 构造带题面的输出；④ `INTERNAL_ERROR` 断言排障提示原样保留。

| HTTP | `error.code` | 含义 | `retryable` |
| --- | --- | --- | --- |
| 400 | `INVALID_REQUEST` | 字段缺失或格式错误（如 `question.text` 或 `student_answer.text` 为空） | false |
| 400 | `TEXT_TOO_LONG` | 题面或解法超长 | false |
| 404 | `NOT_FOUND` | 错题记录不存在或已删除（`history` 系列接口），或接口路径不存在（`/api` 命名空间下未命中的路由） | false |
| 405 | `METHOD_NOT_ALLOWED` | 接口路径存在但请求方法不被支持（如对 `GET /api/diagnose` 发 `POST`）；响应带 `Allow` 头列出支持的方法 | false |
| 429 | `RATE_LIMITED` | 触发限流 | true |
| 500 | `LLM_ERROR` | 模型调用失败 | true |
| 500 | `INTERNAL_ERROR` | 服务内部未预期异常（不属于模型问题的兜底） | true |
| 501 | `PIPELINE_NOT_READY` | 已配置模型密钥，但真实诊断链路尚未接入（骨架阶段专有：宁可失败，不把演示数据当结果返回） | false |
| 504 | `LLM_TIMEOUT` | 模型调用超时（>30s） | true |
| 503 | `RAG_UNAVAILABLE` | 题库不可用（题库文件缺失 / 非法 JSON / 结构不是题目数组）→ **本次诊断整单失败**，不返回半成品结果；`error.message` 为固定用户文案，不含题库路径 | false |

> **题面「无实质内容」不设独立错误码**：空题面按字段校验返回 `400 INVALID_REQUEST`；「纯图片描述」「我不会」这类有字面内容、无解题信息的输入交给模型判定，结论落在 `verdict`（通常 `misreading` 或 `is_correct=false`），**不设 422**——判「有没有实质内容」靠关键词会误伤「求导」「证一下」这类合法短题面。
>
> **方法不匹配时的状态码口径**：取决于**来信方法是不是 GET**，而不是目标接口支持什么。
>
> - 来信**不是 GET**（例：向只支持 GET 的 `/api/history` 发 `POST`）：业务路由与 SPA catch-all 都只是 PARTIAL match，先注册的业务路由胜出 → `405 METHOD_NOT_ALLOWED`（带 `Allow` 头）。开发模式与同源部署一致。
> - 来信**是 GET**（例：向只支持 POST 的 `/api/diagnose` 发 `GET`）：业务路由是 PARTIAL，而 SPA catch-all `GET /{full_path:path}` 是 FULL match，FULL 优先 → 进入 fallback 的 `/api` 分支 → `404 NOT_FOUND`。这是同源部署独有的情形；开发模式（无 `frontend/dist`）下仍为 405。
>
> 两者都是契约形状。因此前端**不应只看状态码**判断「方法不对」，应同时看 `error.code`——只有 `METHOD_NOT_ALLOWED` 才代表方法问题。

### 降级规则（前端必须实现）

| 情况 | 前端表现 |
| --- | --- |
| `similar_questions` 为空数组 | 保留「相似练习」区块，说明「本题暂未匹配到相关练习题」，不显示空列表 |
| `similar_questions` 只返回 1–2 道（不足 `similar_count`） | 按**实际条数**渲染，区块标题与说明不变；不显示「还差 N 道」「题库扩充中」这类补齐提示，也**不得**因为不足 3 道就隐藏区块 |
| `steps[]` 只有首个出错步骤 | 分步对照区只渲染已有步骤，不补占位 |
| `steps[]` 为空数组（判为全对） | **不渲染**「分步对照」区块——既不补占位、也不显示空列表；结论摘要、知识点、相似题照常显示 |
| `knowledge_points` 为空 | 显示「暂无知识点标签」，不打红叉、不阻塞报告 |
| `503 RAG_UNAVAILABLE` | **请求失败，报告无法生成**：展示 `error.message`（后端固定文案，**不含题库路径等内部信息**），保留表单内容；`retryable=false`，不给重试按钮——题库缺失属部署问题，重试仍是 503 |
| `501 PIPELINE_NOT_READY` | 展示 `error.message` 与 `error.code`，`retryable=false` → **不提供重试按钮**（重试仍是 501，属部署未就绪，不是偶发抖动）；保留表单内容 |
| `504 LLM_TIMEOUT` | 保留用户输入，显示重试按钮，**不清空表单** |
| 任一字段缺失（后端异常） | 报告页按「部分结果」渲染，缺失模块折叠，不得整页白屏 |

> **文案口径**：召回有两条路径——命中考点时按考点直接召回；未命中考点时，题干相似度需 ≥ 0.5 才召回。因此降级文案用「相关练习题」而不写「同考点练习」：返回结果可能跨考点。这条只约束呈现文案，不改接口字段。

## 4. 历史与统计接口

> 本节为「错题本」与「简版报告」的数据来源。所有接口**不做鉴权**（一期无账号体系，见 §1）。
> 存储为 SQLite 单文件（`data/app.db`），记录被删除时为**软删除**（`deleted_at` 打标，物理保留）。

### 4.1 `GET /api/health`

健康检查，无参数。返回服务当前状态，供联调/排障判断「此刻诊断接口会返回什么」。

**响应 `200`**

```json
{
  "status": "ok",
  "version": "0.2.2",
  "pipeline_ready": true,
  "fake_mode": false,
  "model": "deepseek-flash",
  "prompt_version": "v0.2.2"
}
```

| 字段 | 类型 | 必有 | 说明 |
| --- | --- | --- | --- |
| `status` | string | 是 | 恒为 `"ok"`；健康与否以此字段为准 |
| `version` | string | 是 | 服务版本号，与 `/openapi.json` 的 `info.version` 同源（`backend/app/__init__.py` 的 `__version__`，发版只改那一处） |
| `pipeline_ready` | bool | 是 | 真实诊断链路是否已接入（代码常量） |
| `fake_mode` | bool | 是 | **此刻**是否返回演示数据（没配密钥或显式 `FAKE_MODE=true`） |
| `model` | string | 是 | 当前配置的模型名（未配置时可能为空串） |
| `prompt_version` | string | 是 | 当前提示词版本 |

**三态判定**（三个字段组合起来才能判断服务处在哪个状态）：

| `fake_mode` | `pipeline_ready` | 含义 |
| --- | --- | --- |
| `true` | — | 返回演示数据（没配密钥，或显式 `FAKE_MODE=true`） |
| `false` | `false` | 配了密钥但真链路没接，`/api/diagnose` 返回 501 |
| `false` | `true` | 真实链路 |

> `fake_mode` 必须与 `/api/diagnose` 响应里的 `meta.fake_mode` 一致；两处说法不一致时，以本接口为准排查配置。

### 4.2 `GET /api/history`

错题列表（分页），按写入顺序倒序（`id DESC`）。

**查询参数**

| 参数 | 类型 | 必填 | 缺省 | 说明 |
| --- | --- | --- | --- | --- |
| `page` | int | 否 | `1` | 页码，`≥1`；小于 1 返回 400 `INVALID_REQUEST` |
| `page_size` | int | 否 | `20` | 每页条数，`1–100`；越界返回 400 `INVALID_REQUEST` |

**响应 `200`**

```json
{
  "items": [
    {
      "diagnosis_id": "dg_20261204_0001",
      "question_preview": "求函数 f(x)=x^3-3x^2+2 在区间 [-1,4] 上的最大值与最小值。",
      "error_type": "logic_gap",
      "is_correct": false,
      "summary": "第 3 步漏掉端点 x=4，最大值算成 2（实际 18）。",
      "created_at": "2026-12-04T10:21:33+08:00"
    }
  ],
  "total": 11,
  "page": 1,
  "page_size": 20
}
```

| 字段 | 类型 | 必有 | 说明 |
| --- | --- | --- | --- |
| `items[]` | object[] | 是 | 列表项，按写入顺序倒序（`id DESC`） |
| `items[].diagnosis_id` | string | 是 | 记录 ID，拼接详情接口路径 |
| `items[].question_preview` | string | 是 | 题面预览，**截断到 80 字** |
| `items[].error_type` | enum \| null | 是 | 五类错因之一；判对（`is_correct=true`）时为 `null` |
| `items[].is_correct` | bool | 是 | 该次解法最终是否正确 |
| `items[].summary` | string | 是 | 一句话结论 |
| `items[].created_at` | string | 是 | ISO 8601 带时区 |
| `total` | int | 是 | 未删除记录总数（供前端算总页数） |
| `page` | int | 是 | 原样回传请求的页码 |
| `page_size` | int | 是 | 原样回传请求的每页条数 |

**分页越界行为**：`page` 超过最后一页时返回 `items: []`（空数组）、`total` 仍为真实总数、`page` 原样回传，**服务端不回退**。前端负责在页码越界时回退到最后一页（**已实现**，见 #95：前端按 `total` 算出最后一页，越界时一步退到位并 `router.replace` 同步 URL，`?page=99` 也只发 2 次请求）。

### 4.3 `GET /api/history/{diagnosis_id}`

单条错题详情，返回**完整诊断结果**（与 `POST /api/diagnose` 的 `200` 响应同构，见 §3）。

**路径参数**

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `diagnosis_id` | string | 是 | 记录 ID |

**响应 `200`**：`DiagnoseResponse` 完整结构（含 `request_id` / `verdict` / `steps` / `knowledge_points` / `similar_questions` / `meta`），字段定义见 §3。

**错误**

| HTTP | `error.code` | 说明 | `retryable` |
| --- | --- | --- | --- |
| 404 | `NOT_FOUND` | 记录不存在或已删除 | false |

### 4.4 `DELETE /api/history/{diagnosis_id}`

删除单条错题（**软删除**，`deleted_at` 打标，不出现在列表/详情/统计中）。

**路径参数**：同 4.3。

**响应 `204`**：无响应体（成功）。

**错误**

| HTTP | `error.code` | 说明 | `retryable` |
| --- | --- | --- | --- |
| 404 | `NOT_FOUND` | 记录不存在或已删除 | false |

> 幂等说明：对不存在的 `diagnosis_id` 反复删除，每次都返回 404（不因「已删」而返回 204）。

### 4.5 `GET /api/report/summary`

个人错题简版报告（薄弱点统计），基于未删除记录聚合。

**响应 `200`**

```json
{
  "total": 12,
  "error_type_distribution": {
    "logic_gap": 5,
    "formula_misuse": 3,
    "concept_confusion": 2
  },
  "top_knowledge_points": [
    { "name": "导数与函数最值", "count": 7 },
    { "name": "闭区间最值定理", "count": 4 }
  ]
}
```

| 字段 | 类型 | 必有 | 说明 |
| --- | --- | --- | --- |
| `total` | int | 是 | 未删除记录总数 |
| `error_type_distribution` | object | 是 | 各错因出现次数，**只统计判错记录**（`error_type` 非空），判对记录不计入 |
| `top_knowledge_points[]` | object[] | 是 | 高频知识点，按次数降序，**最多 5 个** |
| `top_knowledge_points[].name` | string | 是 | 知识点中文名 |
| `top_knowledge_points[].count` | int | 是 | 出现次数 |

**错误**：无业务错误（空库时返回 `total: 0`、空分布、空数组）。

## 5. 版本与变更

- 契约版本记录在本文件顶部；不兼容变更升次版本号（`v0.2`）。
- 变更流程：提 Issue → 三方（AI / 后端 / 前端）确认 → 改本文档 → 改代码。**禁止先改代码再补文档。**
- 字段新增视为兼容变更，但新增字段必须有默认值或允许缺省。

## 6. 待定项

| # | 待定内容 | 影响 |
| --- | --- | --- |
| 1 | 是否需要流式返回（诊断耗时长，可考虑 SSE 渐进展示） | 前端交互、后端实现 |
| 2 | RAG 不可用时是否改为**降级返回**：200 + 空 `similar_questions` + 新增 `meta.rag_degraded=true`，前端据此提示「本轮未能推荐相似题」而不是报错。**本期为整单 503**（见 §3）：降级要新增 `meta` 字段并联动前端文案，属二期 | 前端文案、§3 错误表与降级表 |
| 3 | ~~`error.message` 的清洗范围补齐~~ **已收口（2026-12-14，PR #90 / issue #69）**：`LLMError` / `LLMFormatError` 补上 `user_message`，`INTERNAL_ERROR` 的「该填哪个环境变量」提示有意保留（部署者唯一排障线索，且不含路径/密钥/上游报文）。拦截用例在 `tests/test_contract.py`（逐类扫描 + 上游报文 + 模型输出 + 配置提示，共 4 条） | §3 错误响应的 message 约束；跟踪 issue #69 |

**已定**：Base URL 与端口（`8000`，见第 1 节）、错题存储方案（SQLite 单文件 `data/app.db`）、知识点词表（`docs/knowledge-points.md` 与机器可读副本 `ai/rag/knowledge_points.json`，两份的一致性由 `tests/test_knowledge_vocab.py` 校验）、模型（本期 DeepSeek OpenAI 兼容端点，**交付基线为 `deepseek-flash`**；12-11 的早期基线是 `deepseek-chat`，两者差异见评测报告 §1.2，选型与预算结论见 #10）。`meta.model` 取自 `LLM_MODEL`，换模型只需改环境变量。

> **定稿口径（2026-12-14）**：上表第 1、2 项**不构成 v0.1 的未决空洞**——第 1 项（SSE 流式）与第 2 项（RAG 降级返回）均列**二期**，本期实现固定为「非流式 + RAG 不可用时整单 503」；第 3 项已收口（#69 / PR #90）。也就是说 v0.1 的**报文形状已完全确定**，剩余两项是功能增强，不是形状未定。
