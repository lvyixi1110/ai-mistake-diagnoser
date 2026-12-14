# 评测报告：真实模型基线（2026-12-14）

> 模型：`deepseek-flash`（OpenAI 兼容端点 `https://api.deepseek.com/v1`）
> 提示词版本：`v0.2.2`；知识点词表：24 个 code（12 细分 + 12 上位）；`temperature=0.0`
> 数据集：[`data/eval_dataset.json`](../data/eval_dataset.json)（50 题，错题 41 / 全对 9）
> 原始判定：[`data/eval_predictions.flash_v022.json`](../data/eval_predictions.flash_v022.json)（本次）；[`data/eval_predictions.json`](../data/eval_predictions.json) 为 12-11 `deepseek-chat` 基线，保留对照
> 复现：`LLM_MODEL=deepseek-flash python eval_script.py --run-model --predictions data/eval_predictions.flash_v022.json`

## 1. 结论摘要

| 指标 | 结果 | 说明 |
| --- | --- | --- |
| AI 错因辨别与人工评审一致率 | **32/41 = 78.05%** | 只统计 41 道人工判错的题；全对样本不参与 |
| 全对样本误报率 | **1/9 = 11.11%** | 9 道全对样本中被 AI 误报为错题的比例，越低越好 |
| 漏报（错题判成全对） | **0/41 = 0.00%** | 没有把错题放过去 |
| 对错判断准确率 | **49/50 = 98.00%** | 二分类（对/错）准确率 |
| 知识点 primary 一致率（精确） | **40/50 = 80.00%** | 分母 50 道 gold 可映射题；`UNMAPPED` 0 道 |
| 知识点 primary 一致率（含上位） | **47/50 = 94.00%** | gold 粗 / 模型细，或反过来，都算命中 |
| 知识点 Top-3 命中率（精确 / 含上位） | **48/50 = 96.00% / 49/50 = 98.00%** | 精确未中 id 5（父子关系）/ id 52；含上位仅 id 52 |
| 相似题考点匹配度 | 平均 **2.22 道**；满 3 道 **37/50 = 74%**（目标 ≥75%，**差 1 题未达标**）；零覆盖 **13/50 = 26%** | 纯检索层，不含「配不配」人工判定；未达标原因是题库缺口（见 §4.2） |

一句话：**错因 78.05% 首次越过 65% 阈值，对错 98%、知识点 80%（含上位 94%）、Top-3 96%（含上位 98%）均可用；相似题 26% 的题零覆盖，仍全部落在题库没有对应题的上位考点。**

### 1.1 本次运行的口径说明（交付前需知）

- **3 题在原配置下会被截断**：id 34 / 50 / 56 在 `max_tokens=2000` 时返回 `finish_reason=length`；补跑把上限提到 6000、超时 120s 后全部成功。按当前生产配置（2000 / 30s），这 3 题会失败，**实际可用率是 47/50 = 94%**。
- **本次评测没有启用 `thinking` 关闭开关**：`eval_script.py` 的 `build_client()` 不读 `LLM_THINKING_DISABLED`，也不读 `LLM_TIMEOUT_SECONDS`，所以这批预测是「思考链开启 + 超时 30s + max_tokens 2000」跑出来的，3 题截断也来自这个组合。**开关本身有没有效，本次没有实测**，不能据此下结论。backend 是接了的（`backend/app/services/diagnosis.py` 把 `settings.llm_thinking_disabled` 传给客户端），要验需要走 backend 或 `scripts/smoke_real.py`。
- **交付建议**：把 `max_tokens` 提到 4000、超时提到 60s（生产配置在 `ai/pipeline/diagnose.py` 与 `backend/app/core/config.py`）；如果确认 flash 的思考链可以用 `thinking={"type":"disabled"}` 关掉，再考虑开 `LLM_THINKING_DISABLED`，两者不必同时改。
- 因此上表是「补跑后」的口径，不是「原配置一次跑完」的口径；两者差 3 题，报告不混用。
- **跑批代码版本**：本次在 `origin/feat/prompt-v0.2.2`（`0676db2`，即 #73 的 PR 头）的工作树上跑，该提交的 `ai/client.py` 默认已是 `temperature=0.0`，与合入后的 `dev` 同源。缓存 `generated_at` 是 03:22Z、#73 合入是 03:24Z，时间上早两分钟，但代码一致，所以「`temperature=0.0`」这个口径成立。

## 2. 数据构成

`data/eval_dataset.json` 共 50 题，`source` 均为 `{"name":"自编","ref":"original"}`；topic 为高数 43 道 + 其他（高中/离散基础）7 道。

- 错题 41 道：概念混淆 10 / 公式误用 13 / 逻辑漏洞 6 / 计算笔误 6 / 审题错误 6（每类 ≥ 6）
- 全对样本 9 道（规范配额 8 道；超 1 道是为了保留奇偶函数积分这一考点）

> `eval_dataset.json` 是评测用原始素材（中文错因 / 中文知识点 / 无 `label` 嵌套），**不能被 `scripts/check_samples.py` 读取**；要走标注校验链路需另派生成 `eval-50.jsonl`。两套格式不要混用。

## 3. 50 题评测集结果

命令：

```bash
# 1) 读缓存出统计（纯离线，不调模型）
python eval_script.py --predictions data/eval_predictions.flash_v022.json

# 2) 重跑：eval_script.py 走生产配置（max_tokens=2000 / 超时 30s），
#    flash 有思考链，长题会截断成 error，所以必须补跑一轮
LLM_MODEL=deepseek-flash python eval_script.py --run-model \
  --predictions data/eval_predictions.flash_v022.json
python scripts/eval_retry.py --predictions data/eval_predictions.flash_v022.json

# 3) 知识点 / Top-3 / 相似题三项离线复算（本报告 §1、§3.4、§4.2 的数字都由它产出）
python scripts/eval_kp_metrics.py --predictions data/eval_predictions.flash_v022.json
```

> 第 2 步的补跑不是可选项：本次 50 题里有 3 题（id 34 / 50 / 56）在 `max_tokens=2000` 下返回
> `finish_reason=length`，`scripts/eval_retry.py` 把上限抬到 6000、超时抬到 120s 才拿到结果。
> 只跑 `eval_script.py` 得到的缓存会有 3 条 `error`，`eval_kp_metrics.py` 会把它们排除在分母外
> （分母变 47），数字与本节对不上。

### 3.1 各错因命中率

| 错因 | 命中 / 总数 |
| --- | --- |
| 概念混淆 | 8/10 |
| 公式误用 | 8/13 |
| 逻辑漏洞 | **5/6** |
| 计算笔误 | **5/6** |
| 审题错误 | **6/6** |

### 3.2 全对样本被误报的类型（1 道）

| AI 判成的类型 | 题数 |
| --- | --- |
| 逻辑漏洞 | 1 |

### 3.3 错题错因分歧（9 道）

| 人工 → AI | 题数 |
| --- | --- |
| 公式误用 → 计算笔误 | 3 |
| 公式误用 → 概念混淆 | 2 |
| 概念混淆 → 公式误用 | 2 |
| 逻辑漏洞 → 计算笔误 | 1 |
| 计算笔误 → 公式误用 | 1 |

观察：

- **审题错误 6/6**：v0.2.1 只有 1/6，这次全部判对，是「审题核对」段最直接的收益。
- **计算笔误 5/6**：v0.2.1 为 0/6，只剩 1 道被判成公式误用；机械失误与公式错用的边界基本立住。
- **逻辑漏洞 5/6**：从 6/6 回退 1 道（被判成计算笔误），是「笔误优先」规则的代价。
- **公式误用 8/13**：有 3 道被判成计算笔误，说明模型对「公式错」与「算错」的边界仍偏保守。
- 误报 **1/9 = 11.11%**：唯一一例仍判成逻辑漏洞，方向还是「过程省略但结论正确」。
- 漏报 0：没有把错题放过去。

### 3.4 知识点（50 题，本次新增）

- **primary 精确 40/50 = 80.00%，含上位 47/50 = 94.00%**。3 道真错：id 50（gold 导数与函数最值 → 模型闭区间最值）、id 52（gold 导数与函数最值 → 模型函数性质）、id 59（gold 导数与函数最值 → 模型函数性质）。
- 10 道精确不一致里有 **7 道是「gold 粗、模型细」**（如 gold `CALC-LIMIT`、模型 `CALC-LIMIT-EQUIV`），按 #18 口径算含上位命中。这是精确率 80%、含上位 94% 的原因。
- **Top-3 精确 48/50 = 96.00%，含上位 49/50 = 98.00%**：精确未中 id 5（父子关系）与 id 52；含上位只未中 id 52。
- **`UNMAPPED` 0/50**：词表 24 个 code 后，模型输出全部落进词表；之前用旧缓存算出的 32% 是词表升级前的假低值，已废弃。
- 口径：分母 = 50 道 gold 可映射题；精确 = code 完全相同；含上位 = 父子任一侧命中（`children` 双向）。

## 4. 校准题 5 题（2026-12-11，`deepseek-chat`）

> 本节是 12-11 那轮的校准题记录，保留作对照；本次 `deepseek-flash` 未重跑校准题，50 题的三项指标见 §1 / §3.4 / §4.2。

命令：

```bash
python eval_script.py --calibration --run-model
```

| 题号 | 人工错因 | AI 错因 | 一致 | primary 知识点 | Top-3 | 相似题 |
| --- | --- | --- | --- | --- | --- | --- |
| calib-01 | logic_gap | logic_gap | 是 | 是 | 是 | 3 |
| calib-02 | formula_misuse | formula_misuse | 是 | 是 | 是 | 1 |
| calib-03 | concept_confusion | concept_confusion | 是 | 是 | 是 | 2 |
| calib-04 | calculation_slip | concept_confusion | 否 | 是 | 是 | 2 |
| calib-05 | misreading | misreading | 是 | 是 | 是 | 2 |

> 表中「相似题」列是 **2026-12-11 那次运行**的值（当时题库 16 道）。题库补至 36 道（12 个考点各 3 道）后，用 `calib_predictions.json` 里模型判定的知识点按当前题库复算，5 道均为 3 道 —— 平均 3.0、满 3 道 5/5，见 §4.2。这一列只依赖检索层，复算不需要重跑模型。

### 4.1 一个分歧，以及样本的不稳定

- **calib-04**：学生把 `f(2)` 算成 2（实际 -2），人工判「计算笔误」。v0.2.0 判 `logic_gap`，v0.2.1 改判 `concept_confusion`——**判定变了，但两版都不对**。提示词规则写了「思路对、只是代入/算术算错 → calculation_slip」，模型没有照做，和 12-11 那次 §3.1 的 0/6 互相印证（本次 flash 为 3/6）。
- **校准题错因 3/5 → 4/5 不能归因于提示词改进**：5 道样本单题翻转就是 ±20pp，`calib-05` 在两次运行里分别判过 `logic_gap` 和 `misreading`，属于模型不稳定 + 口径未对齐。
- `calib-05` 仍需靠盲标把「越出定义域算审题还是逻辑」定死，否则每次重跑都可能翻。

### 4.2 RAG 相似题

- 检索规则：**有考点匹配 → 直接召回**（上位 code 先按 `children` 展开）；**无考点匹配 → 题干相似度必须 ≥ 0.5**。
- **50 题实测（v0.2.2，题库 36 道）**：平均 **2.22 道**，满 3 道 **37/50 = 74%**，零覆盖 **13/50 = 26%**。
- **零覆盖的 13 题全部落在题库没有对应题的上位考点**：`CALC-SERIES`（级数，3 题）、`CALC-MULTIVAR`（多元微分 / 偏导，3 题）、`CALC-ODE`（微分方程，2 题）、`CALC-IMPROPER`（反常积分，1 题）、`MATH-FUNC`（函数性质，2 题）、`MATH-INEQ`（不等式，1 题）、`MATH-PROOF`（证明，1 题）。这些 code 在词表里存在、标注语义正确，但题库没有题，检索必然 0。
- **5 道校准题的 3.0 道 / 5/5 是「考点已命中」下的上限，不能外推到 50 题**：那 5 道正好都落在有题的细分考点上；50 题里有 16 道的 primary 是上述无题上位 code。
- 「配不配」仍未验：需要人工标 5 道同考点相关度（#18 ③）；数量达标不等于题目对练。

复算入口（只走检索层，不调模型；需在后端依赖环境里跑）：

```python
import json
from ai.rag.retriever import QuestionBank

bank = QuestionBank.load()                      # 默认读 ai/rag/questions.json
pred = json.load(open("data/calib_predictions.json", encoding="utf-8"))["items"]
gold = {json.loads(l)["id"]: json.loads(l) for l in open(
    "data/samples/calibration/calib-set.jsonl", encoding="utf-8") if l.strip()}
counts = [len(bank.search(knowledge_points=p["knowledge_points"], k=3,
                          exclude_text=gold[p["id"]]["question"]["text"])) for p in pred]
print(counts, sum(counts) / len(counts), sum(c >= 3 for c in counts))
```

把 `p["knowledge_points"]` 换成 `gold[p["id"]]["label"]["knowledge_points"]` 就是按 gold 复算；把 `knowledge_points` 传空列表即模拟 `UNMAPPED` 分支。

## 5. 结论与范围决策

- 阈值：#17 第一批「错因一致率 ≥ 65%」「对错判断准确率 ≥ 90%」。本次错因 **78.05% 已过 65%**，对错 **98.00% 已过 90%**；但这是**同一 50 题上调参**的样本内结果（见 §9.4），验收结论仍由 #17 定。
- 知识点与相似题本次首次有 50 题数：primary 精确 80% / 含上位 94%、Top-3 96% / 98%、相似题平均 2.22 道 / 满 3 道 74%。**按 #17 第二批「覆盖 ≥75%」的口径，相似题这一项差 1 题未达标**，原因是题库只覆盖 12 个考点、13 道题的考点没有题（§4.2），不调低阈值。#17 第二批阈值见 README §8。
- 现有数字不足以支撑“全学科可用”的承诺。按 README 既定降级策略，**本期只保高数**；数据集含 7 道高中/离散基础题，用于补足错因分布，不改变这个范围结论。
- 交付前优先级：① 修 `max_tokens` / 超时（否则约 6% 请求失败）；② 公式误用 8/13 与逻辑漏洞回退 5/6 是下一轮错因的失分点；③ 相似题 13 题零覆盖，需补题库或在前端明说「该考点暂无同类题」。

## 6. 变更记录

| 日期 | 数据集 | 提示词 | 错因一致率 | 全对误报率 | 说明 |
| --- | --- | --- | --- | --- | --- |
| 2026-12-10 | 31 错 + 19 对 | v0.2.0 | 58.06% | 36.84% | 首版基线 |
| 2026-12-10 | 31 错 + 19 对 | v0.2.1 | 67.74% | 26.32% | 加「跳步判对」「计算笔误优先」规则 |
| 2026-12-11 | 41 错 + 9 对（id 重排） | v0.2.1 | 51.22% | 44.44% | 首次补样；id 重排导致 diff 失真，已废弃 |
| 2026-12-11 | 41 错 + 9 对（稳定 id） | v0.2.1 | **58.54%** | 44.44% | 保留 36 道原题 id；移除 14 道；新增 14 道；按 §5 重裁 4 道 |
| 2026-12-14 | 41 错 + 9 对 | v0.2.1 | **56.10%** | 22.22% | 换 `deepseek-flash`；词表 24 code；5 题补跑（max_tokens 4000/6000、超时 120s） |
| 2026-12-14 | 41 错 + 9 对（同上） | v0.2.2 | **75.61%** | 11.11% | `deepseek-chat` 消融：提示词定向修审题/计算笔误；同集调参，见 §9 |
| 2026-12-14 | 41 错 + 9 对（同上） | v0.2.2 | **78.05%** | 11.11% | 交付口径：`deepseek-flash` + v0.2.2；3 题补跑（max_tokens 6000、超时 120s） |

**12-11 数据集补样的实际口径**（保留，供对照）：

- **保留 36 道原题，id 不变**（1–50 中未删除的题）
- **移除 14 道**：10 道全对样本（8/12/20/21/22/29/31/36/42/46）+ 4 道重复的链式法则公式题（10/17/41/47）
- **新增 14 道**（id 51–64）：补样 10 道（逻辑 1 / 概念 2 / 公式 1 / 审题 6）+ 纯逻辑 4 道（漏分支、漏端点、以特例代一般、循环论证）
- **按 §5 重裁 4 道**：`lim(tan x - sin x)/x³` 与 `∫1/x²` 改 `formula_misuse`；`1/x` 单调性、`x³` 单调性改 `concept_confusion`
- 这样「逻辑漏洞」6 道全部是 §4.3 的纯逻辑正例，不再和 §4.1/§4.2/§4.5 重叠

> 换数据集后的数字不能与上一行直接比较；它衡量的是新的、五类更均衡的基准。换模型后的数字（12-14 行）也不能与 12-11 行直接比较：错因 58.54% → 56.10% 是模型与词表同时变化的结果，不是单一因素。

## 7. 模型名说明

交付基线固定为 **`deepseek-flash`**（官方端点 `https://api.deepseek.com/v1`），提示词 v0.2.2、`temperature=0.0`。预测缓存 `eval_predictions.flash_v022.json` 记录 `model` 与 `prompt_version`；`eval_predictions.flash.json`（v0.2.1 + flash，56.10%）与 `eval_predictions.json`（12-11 chat，58.54%）保留作历史对照，不与本次并列比较，两者都能用 `scripts/eval_kp_metrics.py` 复算。

## 8. 相关 Issue

- #10 模型服务商/版本/预算（当前：DeepSeek `deepseek-flash`）
- #14 50 道评测集（本次补样、重裁与分布）
- #16 RAG 题库来源与扩题库
- #18 评测脚本与报告
- #49 提示词 v0.2.1 / RAG 双阈值 / 评测元数据

## 9. 消融：`deepseek-chat` 上的 v0.2.2（对照）

> 本节是 PR #73 的原始评测（chat），保留用于对比提示词效果；**交付口径以 §1 的 `deepseek-flash` 为准**（78.05%）。

> 模型：`deepseek-chat`　提示词：`v0.2.2`　`temperature=0.0`　数据集：同一 50 题（41 错 + 9 对）
> 预测落盘：[`data/eval_predictions_v0.2.2.json`](../data/eval_predictions_v0.2.2.json)
> 运行：50/50 成功，0 失败；usage 合计 43,104 token（prompt 35,008 / completion 8,096，缓存命中 17,024）；单轮运行，未重复采样。

### 9.1 总指标对比

| 指标 | v0.2.1（基线） | v0.2.2 | 变化 |
| --- | --- | --- | --- |
| 错因辨别一致率 | 24/41 = 58.54% | **31/41 = 75.61%** | +17.07pp（净增 7 题） |
| 对错判断准确率 | 46/50 = 92.00% | **48/50 = 96.00%** | +4.00pp |
| 全对样本误报率 | 4/9 = 44.44% | **1/9 = 11.11%** | −33.33pp（少误报 3 题） |
| 漏报（错题判对） | 0/41 = 0.00% | 1/41 = 2.44% | +1 题（id=39） |

- 错因一致率已过 README 阈值 ≥ 65%；对错判断高于 ≥ 90%。
- 单题翻转：错因 ±2.44pp、对错 ±2.00pp。净增 7 题（+17.07pp）大于波动，但类别之间有取舍（见 9.2）。

### 9.2 各错因命中率

| 错因 | v0.2.1 | v0.2.2 |
| --- | --- | --- |
| 概念混淆 | 7/10 | 9/10 |
| 公式误用 | 10/13 | 10/13 |
| 逻辑漏洞 | 6/6 | 4/6 |
| 计算笔误 | 0/6 | **4/6** |
| 审题错误 | 1/6 | **4/6** |

剩余分歧 10 道：计算笔误 → 公式误用 2；公式误用 → 概念混淆 1、→ 计算笔误 1、→ `None` 1；逻辑漏洞 → 计算笔误 1、→ 概念混淆 1；概念混淆 → 公式误用 1；审题错误 → 公式误用 1、→ 概念混淆 1。

观察：两处最大失分点（计算笔误 0/6、审题错误 1/6）被拉到 4/6；代价是逻辑漏洞从 6/6 回退 2 题，以及新增 1 道漏报。模型开始区分「机械算错」与「方法错」，但边界上仍有把笔误说成公式误用（2 道）的残留。

### 9.3 本轮改了什么

- 新增 `v0.2.2` 版 verdict / steps 提示词：给出「审题核对」与「计算笔误核对」两段可判定规则，明确边界例（把极小值当最大值 → 审题；闭区间漏端点 → 逻辑漏洞；漏 `+C`、只写一个根、忘代回 → 计算笔误），并规定主因优先级 `misreading > concept_confusion > formula_misuse > logic_gap > calculation_slip`（提交 `aa27502`）。
- `LLMClient` 默认 `temperature` 0.2 → 0.0，固定随机性（对应 P0-1「单题翻转大于改进幅度」的风险）；新增测试钉住该默认值。
- 未改评测集、未改评分口径。

### 9.4 口径与风险（不要省略）

- **同集调参**：v0.2.2 就是对着这 41 道错题的失分点改的，复跑仍用同一集合，75.61% 属于**样本内**结果，偏乐观，不能外推为未见题目的泛化能力。
- 截图里「是否接受就在这 50 题上调参」尚未形成团队结论；本轮按「接受」执行并在此留痕。若验收要求独立验证集（如固定 10 题只做验收），需另划并重算，届时该数字要重报。
- 只跑了一轮，没有重复采样；temperature=0 降低但不消除波动。
- 全对样本仅 9 道，误报 4→1 对应 3 道题，11.11% 这个数的抽样误差很大。
- 预测文件与 `eval_predictions.json` 分开存放，v0.2.1 基线没有被覆盖，可随时复算对比。

### 9.5 复现

不调模型、直接复算已落盘的预测（项目自带评分器，不覆盖基线缓存）：

```bash
python eval_script.py --predictions data/eval_predictions_v0.2.2.json
```

输出与 §9.1 一致：错因 31/41 = 75.61%、误报 1/9 = 11.11%、漏报 1/41、对错 48/50 = 96.00%。

要重新调用模型跑一遍（约 50 次请求，会覆盖基线缓存，先备份）：

```bash
cp data/eval_predictions.json data/eval_predictions.v0.2.1.json
python eval_script.py --run-model
```

本次为避免覆盖基线、并支持逐题断点续跑，用的是仓库外的一次性脚本；**现在仓库内已有等价工具**，复现不必再写脚本：

```bash
# 失败题补跑（抬高 max_tokens / 超时，只动 error 非空的题）
python scripts/eval_retry.py --predictions data/eval_predictions.flash_v022.json
# 知识点 / Top-3 / 相似题三项离线复算
python scripts/eval_kp_metrics.py --predictions data/eval_predictions.flash_v022.json
```

结果已按 `eval_script.py` 的同一格式存为 `data/eval_predictions_v0.2.2.json`（chat）与 `data/eval_predictions.flash_v022.json`（flash，交付口径）。
