# AI 链路

诊断主链路：**先定位，再教学**。这里的代码只产出结构化结果，不碰 HTTP 和数据库；Web 层的映射在 `backend/app/services/diagnosis.py`。

## 目录

```
ai/
├── client.py            # OpenAI 兼容的 Chat Completions 客户端（只依赖 httpx）
├── errors.py            # 异常 → 契约错误码（504 / 429 / 500 / 503）
├── schema.py            # 把模型输出收敛成契约形状
├── prompts/             # 版本化提示词：<stage>.<system|user>.<version>.md
├── pipeline/diagnose.py # 两次调用：verdict → steps，再挂知识点与相似题
└── rag/
    ├── knowledge_points.json  # 知识点词表（权威文档见 docs/knowledge-points.md）
    ├── questions.json         # 私有题库（受控来源，目标每考点 ≥ 3 道）
    ├── retriever.py           # 知识点 + 题干相似度检索
    └── vocab.py               # 词表加载与提示词渲染
```

## 一次诊断发生了什么

1. **verdict**（1 次模型调用）：判对错、定位首个出错步骤、选错因、从词表挑知识点，输出一句话结论。提示词明确禁止给完整答案。
2. **steps**（判错时再 1 次）：按「首个出错步骤」拆解对照，只写到出错处，`difference` 点明差异。判对时跳过这一调用。
3. **相似题**：不再问模型，从 `rag/questions.json` 按知识点 + 题干相似度检索，**排除原题**，不足额就返回实际数量（契约允许）。

模型只负责「判断与讲解」，标签体系和题目来源都在代码里，幻觉没有发挥空间。

## 接一个模型

`.env` 里三个变量就够：

```bash
LLM_API_KEY=sk-xxx
LLM_BASE_URL=https://api.openai.com/v1     # 换服务商只改这里
LLM_MODEL=gpt-4o-mini                      # 或 doubao-xxx / deepseek-chat
```

任何 OpenAI 兼容端点都能用（豆包、DeepSeek、通义、vLLM 自建）。若某个端点不认 `response_format`，设 `LLM_JSON_MODE=false`，改由提示词约束 JSON 输出。

不配 `LLM_API_KEY` 时服务仍以**假数据模式**启动，返回契约示例，前后端联调不受影响。

## 改提示词

```bash
cp ai/prompts/verdict.system.v0.2.0.md ai/prompts/verdict.system.v0.3.0.md
# 改内容，然后把 ai/prompts/__init__.py 的 PROMPT_VERSION 改成 v0.3.0
```

旧版本文件保留在仓库里，评测报告才能说清「这份指标是哪个版本的提示词跑出来的」。

## 测试

```bash
pytest tests/test_ai_pipeline.py tests/test_diagnose_real.py
```

用例全部用 `FakeClient` / `httpx.MockTransport`，不需要真实密钥，也不会产生调用费用。

## 真实模型冒烟（M2 基线）

配好 `.env` 后，用 `scripts/smoke_real.py` 脱离 Web 服务直接调一次真实模型，
验证 CoT + RAG 链路端到端跑通（会真的发请求、产生少量 token 费用，一次约几分钱）：

```bash
# backend/.env 里填好 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
python scripts/smoke_real.py                        # 用内置的校准题 calib-01
python scripts/smoke_real.py --question "…" --answer "…"   # 或传入自定义题
python scripts/smoke_real.py --save out.json        # 把诊断结果落盘，便于留档
```

不配 key 时脚本会友好报「缺少配置」并退出，不会发请求。这是 M2 收尾「真实模型基线」
的一键自检入口，与 pytest 里用 FakeClient 的路径互补。

## 连接复用与截断重试（#99）

两件都在 `client.py`，都属于「不影响正确性但决定体验」的事：

- **一个 `LLMClient` 一个连接池**。一次诊断是两次串行调用（verdict → steps），
  共用同一连接即只付一次 DNS + TCP + TLS；跨境端点单次握手常在 100–300ms，
  而这段时间正好是用户盯着转圈的时间。`backend/app/services/diagnosis.py`
  按配置复用一个客户端实例，进程退出由 `lifespan` 调 `close_llm_client()` 关池。
  实测：两次调用 → 2 次请求、**1 次 TCP 连接**（本地 HTTP 服务计连接数）。
- **`finish_reason=length` 会降级重试一次**。截断不是「模型坏了」，是「配额不够」，
  所以抛 `LLMTruncatedError`（`LLMFormatError` 的子类，对外仍是 `LLM_ERROR` 语义），
  由客户端把 `max_tokens × 1.5` 再跑一次（端点既然开了 `thinking` 就顺手关掉，没开则不注入——`#111`）；再截断才抛给用户。
  **429 / 超时不走这条路径**——那两条的处置方式（立刻抛、让前端退避）已有用例钉住。

自建的连接池归 `LLMClient` 所有；测试里注入的 `http=` 由调用方负责关闭，`close()` 不去碰。

## 已知边界

- 题库持续扩充中（当前数量与分布见 `rag/questions.json`），现阶段只够演示与流程验证；50 题评测集（#14）进来后替换 `questions.json` 即可，检索接口不变。
- 检索是一期实现（知识点加权 + 字符二元组相似度），题库上千条时换向量检索，`QuestionBank.search` 签名不变。
- 知识点词表 v0.1 现有 24 个 code（12 个细分 + 12 个上位），`UNMAPPED` 的比例是下一步扩表的依据；上位 code 通过 `children` 在检索时向下展开。