# AI 错题 · 解题诊断器

> 输入「原题 + 学生的错解」，由 AI 定位首个思维卡点，输出错因诊断、知识点标签、对照分步解析与同类习题——不止判对错，而是让用户在错题里真正学会。

[![Status](https://img.shields.io/badge/status-立项阶段-yellow)]() [![Version](https://img.shields.io/badge/version-v0.1%20(一期)-blue)]() [![Visibility](https://img.shields.io/badge/repository-public-brightgreen)]() [![License](https://img.shields.io/badge/license-MIT-green)](LICENSE) [![CI](https://github.com/lvyixi1110/ai-mistake-diagnoser/actions/workflows/ci.yml/badge.svg)](https://github.com/lvyixi1110/ai-mistake-diagnoser/actions/workflows/ci.yml)

| 仓库信息 | 内容 |
| --- | --- |
| 地址 | https://github.com/lvyixi1110/ai-mistake-diagnoser |
| 可见性 | 公开（public）—— 任何人可阅读、Fork、提 Issue；写入权限仅限团队成员 |
| 协作者 | @Nothing-mash（陈慧祺）、@Wcyy1031（王成媛）、@lvyixi1110（李奕欣） |
| 默认分支 | `main`（受保护，仅接受 PR 合并） |
| 看哪个分支 | **进度看 `dev`**。`main` 是最近一次「验证过的快照」，只在里程碑时快进并打 tag（见 [第 12 节](#12-协作方式)），平时落后于 `dev` 是正常状态 |
| 许可证 | [MIT](LICENSE) —— 可自由使用、修改、分发，保留版权声明即可 |

---

## 目录

- [1. 项目背景](#1-项目背景)
- [2. 目标用户与使用场景](#2-目标用户与使用场景)
- [3. 项目目标](#3-项目目标)
- [4. 核心功能](#4-核心功能)
- [5. 技术方案](#5-技术方案)
- [6. 范围边界](#6-范围边界)
- [7. 交付成果](#7-交付成果)
- [8. 测试与评价方法](#8-测试与评价方法)
- [9. 目录结构](#9-目录结构)
- [10. 本地运行](#10-本地运行)
- [11. 开发计划](#11-开发计划)
- [12. 协作方式](#12-协作方式)
- [13. 贡献规范](#13-贡献规范)
- [14. 沟通安排](#14-沟通安排)
- [15. 团队分工](#15-团队分工)
- [16. 待补充事项](#16-待补充事项)

---

## 1. 项目背景

现有搜题类工具的主流形态是「拍照 / 输入题目 → 直接给出标准答案」。对已经做错题的学生来说，这条路有两个问题：

1. **容易抄答案。** 看到标准答案就结束，跳过了「我为什么会想错」这个关键环节。
2. **不知道错在哪一步。** 学生自己能感知「这题我做错了」，但往往说不清是概念没懂、公式记错，还是中途某一步逻辑断了。

本项目把诊断对象从「题目」换成「题目 + 学生的错误解法」，让 AI 先定位思维卡点，再进行教学。核心主张是：**先定位思维错误，再教学，避免直接给答案。**

## 2. 目标用户与使用场景

| 用户群体 | 典型场景 | 核心诉求 |
| --- | --- | --- |
| 大学生 | 课后订正作业、期末复盘 | 快速知道哪一步错了、对应哪个知识点 |
| 考研刷题群体 | 长期错题复盘、薄弱点排查 | 错题可归档，能看出自己的薄弱点分布 |
| 家教老师 | 分析学生的思维漏洞 | 用一份结构化报告替代口头反复追问 |

三个场景共用的判断标准是：**诊断结果要能指出具体步骤和具体错因，而不是笼统地说「这题不对」。**

## 3. 项目目标

**总目标**：构建一个可用的 B/S 架构 Web 应用，对学生的错解做出可解释、可验证的步骤级诊断。

| 阶段 | 目标 | 状态 |
| --- | --- | --- |
| 一期（本期） | 文本粘贴录入题目与错解，输出可视化诊断报告 | **2026-12-15 交付** |
| 二期 | 支持拍照 / 图片上传录入（OCR 或 多模态模型） | 规划中，不在本期范围 |

> 一期的时间安排见 [第 11 节开发计划](#11-开发计划)，阶段划分与负责人已落实到 Issue 里程碑。

## 4. 核心功能

1. **错解诊断** —— 定位首个出错步骤，并把错因归入以下五类之一：
   - 概念混淆
   - 公式误用
   - 逻辑漏洞
   - 计算笔误
   - 审题错误
2. **知识点标签** —— 为每道错题生成标准化知识点标签，支撑错题归档与薄弱点统计。
3. **对照分步讲解** —— 将学生的错误步骤与标准思路逐步对齐，逐一点明差异所在。
4. **相似练习推荐** —— 按知识点推送同考点的相似习题（单次输出 3 道）。
5. **错题管理** —— 本地保存错题记录，生成个人错题简版报告。

## 5. 技术方案

采用 **LLM + CoT 思维链推理**，并配合 **RAG 检索私有题库** 降低模型幻觉。

实现落在顶层 [`ai/`](ai/README.md)：一次诊断 = 两次模型调用（先定位、再讲步骤）+ 一次题库检索。知识点只能从 [`docs/knowledge-points.md`](docs/knowledge-points.md) 的词表里选，相似题只从受控题库里捞且排除原题，模型不参与「造标签」和「造题」。

```
输入：原题 + 学生的错误解法
        │
        ▼
   ┌─────────────────────────────┐
   │  CoT 分步推理（逐步校验）      │
   │  + RAG 检索私有题库校准知识     │
   └─────────────────────────────┘
        │
        ▼
输出：错因诊断 · 知识点标签 · 对照解析 · 3 道相似题
```

设计要点：

- **先定位再教学**：推理链路必须先产出「首个出错步骤 + 错因类别」，才允许生成讲解；不直接输出标准答案。
- **RAG 校准**：知识点标签与相似题从受控题库中检索，避免模型自由发挥导致标签体系发散。
- **可评测**：每次诊断输出结构化字段（出错步骤、错因类别、知识点标签列表），便于与人工标注逐项对比。

> 提示词、检索与模型接入的细节见 [`ai/README.md`](ai/README.md)；知识点词表见 [`docs/knowledge-points.md`](docs/knowledge-points.md)；模型选型与调用预算仍未定（#10）。

### 技术栈（已定稿）

| 层 | 选型 | 版本建议 | 选择理由 |
| --- | --- | --- | --- |
| 后端 | **FastAPI** | Python 3.11+ / FastAPI 0.115+ | 原生 `async`，LLM 调用是长耗时 IO，异步避免阻塞；Pydantic 入参校验可直接落地契约里的字段约束 |
| 前端 | **Vue 3** + Vite | Vue 3.5+ / Vite 6+ | 组合式 API 适合报告页这类数据驱动的多模块渲染；Vite 启动快，开发期热更新体验好 |
| 存储 | **SQLite** | Python 标准库 `sqlite3` | 零依赖、单文件存储，无需安装任何数据库服务；课程场景数据量小，SQLite 完全够用，便于新成员与 CI 直接运行 |
| 服务通信 | REST / JSON | — | 见 [`docs/api-contract.md`](docs/api-contract.md) |

**为什么只用 SQLite**：诊断结果数据量小、单机部署，SQLite 单文件即可满足，省去数据库服务的安装与配置成本；Python 标准库 `sqlite3` 直接可用，无需任何额外依赖。

> 决策记录见 Issue [#1](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/1)。切换数据库只影响 `backend` 数据访问层，接口契约不变。

## 6. 范围边界

**本期做：**

- 文本粘贴方式录入原题与错解。
- 五类错因的步骤级诊断 + 知识点标签 + 对照解析 + 相似题推荐。
- 本地错题存储与简版个人报告。
- 50 道题的标注测试集与配套评测脚本。

**本期不做（明确排除）：**

- 拍照 / 图片上传（二期）。
- 多用户账号体系、云端同步、社交与分享功能。
- 全学科题库的完整覆盖（题库范围以标注数据集为准）。
- 主观题（作文、论述题）的自动评分。

**已知限制**（写下来，别让它在演示当天变成惊讶，见 [#102](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/102)）：

- **单用户、无隔离**：`diagnoses` 表没有 user 字段，`/api/history` 返回全局列表。本期不做账号体系（加了就要做登录，得不偿失）；**两台客户端同时用会看到彼此的记录**。
- **单进程 / 单 worker**：SQLite 本地文件 + 进程内锁，默认假设一个 uvicorn worker；多 worker 下幂等与软删的并发语义没有保证（[#98](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/98)）。
- **自身不限流**：429 是把上游的限流翻译过来，本服务不按 IP / `request_id` 限速——每个请求都是两次模型调用，成本由调用方决定。
- **假数据模式返回固定示例**：没有可用密钥时 `meta.fake_mode=true`，结论与分步解析是**固定示例、与所提题目无关**（`verdict.summary` 带「【演示模式·固定示例…】」前缀，报告页有横栏）。
- **演示部署只监听本机**：默认绑 `127.0.0.1`，不要改成 `0.0.0.0` 开到公网（细节与替代做法见第 10 节）。

## 7. 交付成果

| 交付物 | 说明 | 当前位置 / 状态 |
| --- | --- | --- |
| B/S 架构 Web 应用 | 题目录入页 + 可视化诊断报告页，可本地部署运行 | [`frontend/`](frontend/) + [`backend/`](backend/)；开发模式与**单端口同源部署**均可用（`npm run build` 后由后端挂 `StaticFiles` + SPA fallback，见第 10 节、#57） |
| AI 诊断服务 | Python 封装的诊断 API（错因、标签、解析、相似题） | [`ai/`](ai/)；真实链路已用 `deepseek-flash` 跑通，见 [`docs/eval-report.md`](docs/eval-report.md) |
| 标注测试集 | 50 道题，配套人工标注的错因与知识点 | [`data/eval_dataset.json`](data/eval_dataset.json) 已交付（错题 41 / 全对 9，五类错因均 ≥ 6），[`data/samples/`](data/samples/) 另有标注规范 v0.2 与 6 道校准题（5 类错因各 1 道 + 1 道全对样本；#14 · #46 · #53 · #91） |
| 评测报告 | 按第 8 节四项指标出具的评测结果 | [`docs/eval-report.md`](docs/eval-report.md) 已出基线（2026-12-14，deepseek-flash，提示词 v0.2.2；四项指标均有 50 题数）（#18 · #49 · #53） |
| 项目文档 | 立项书、接口文档、标注规范、使用说明 | [接口契约](docs/api-contract.md)（**v0.1 已定稿，2026-12-14**）、[知识点词表](docs/knowledge-points.md)、[标注规范](docs/labeling-guide.md)、[手工回归清单](docs/manual-test.md) 均已交付（#12 已关闭；规范经 #40 评审、#42 修复）；立项书为外部文档，不在仓库内 |
| 演示材料 | 演示前自检、5 分钟分秒脚本、失败预案、PPT 大纲 | [`docs/demo-5min.md`](docs/demo-5min.md) 已出（对应 tag `v0.2.2`）；PPT 目前只有大纲，待定时长与评分维度后出片 |

## 8. 测试与评价方法

以 50 道人工标注题作为基准集，评测四项指标 + 一项补充指标：

| 指标 | 含义 | 目标值 |
| --- | --- | --- |
| AI 错因辨别与人工评审一致率 | AI 判定的错因类别与人工评审结论的一致程度 | **≥ 65%**（分母 = 数据集中 `is_correct=false` 的题数，当前 41） |
| AI 与人工标注一致率 | 知识点标签与人工标注的吻合度 | **≥ 75%（精确）/ ≥ 90%（含上位）**（分母 = 50 道 gold 可映射题） |
| 知识点 Top-3 命中率 | 人工标注知识点出现在 AI 返回前 3 个标签中的比例 | **≥ 95%**（50 题） |
| 相似题考点匹配度 | 推荐习题与目标考点的匹配程度 | **有覆盖 ≥ 75%、平均 ≥ 2.0 道**（50 题；「配不配」见报告 §4.3）。当前 50/50 = **100%、3.00 道，达标**；质量抽样 8 对练 / 7 部分 / 0 不配 |
| 对错判断准确率（补充指标，立项四项之外） | 50 题上 `is_correct` 二分类准确率 | **≥ 90%**（50 题） |

> 测法（对错判断准确率）：每次模型/提示词变更后重跑 `python eval_script.py --run-model`，在同一数据集上按 `is_correct=false` 的题算错因、按 50 题算对错。当前基线（2026-12-14，`deepseek-flash` + v0.2.2 + **关闭思考链**，与生产同口径）：错因 30/41 = 73.17%，对错 47/50 = 94.00%；12-11 基线（chat + v0.2.1）为 24/41 = 58.54%、46/50 = 92.00%；#73 的 chat + v0.2.2 消融为 31/41 = 75.61%，思考链开启的 flash 消融为 32/41 = 78.05%，见报告 §1.2 / §9。
>
> 通过阈值：**错因一致率与对错判断准确率已于 2026-12-11 定稿**；验收按上表**五项**判定（前四项为立项指标，第五项为补充指标）。知识点一致率、Top-3 命中率、相似题考点匹配度已于 2026-12-14 依本次 50 题基线**确认**（#17 第二批，@Wcyy1031 于 2026-12-14 确认）。
>
> **真实基线（2026-12-14，`deepseek-flash`，提示词 v0.2.2，`temperature=0.0`，`LLM_THINKING_DISABLED=true`，与生产同口径）**：错因 30/41 = 73.17%；误报 2/9 = 22.22%；漏报 1/41；对错 47/50 = 94.00%；primary 39/50 = 78.00%（含上位 46/50 = 92.00%）、Top-3 49/50 = 98.00%、`UNMAPPED` 0/50；相似题平均 3.00 道、满 3 道 50/50 = 100%、零覆盖 0/50（题库补至 57 道，新增 21 道覆盖 7 个上位 code）。**50 题一次跑通、0 失败，总耗时 81 秒**。四项立项指标 + 一项补充指标（对错判断准确率）**五项均已达标**。**v0.2.2 是对着同一 50 题的失分点改的，73.17% 属样本内结果，不能当作未见题目的泛化估计**（报告 §9.4）。详见 [`docs/eval-report.md`](docs/eval-report.md)。
>
> **口径提醒**：四项指标都有 50 题数，三项要看口径。① 知识点同时给精确/含上位：gold 粗、模型细（如 gold `CALC-LIMIT`、模型 `CALC-LIMIT-EQUIV`）算含上位命中，精确率因此只有 78%。② 相似题 3.00 道是**检索层覆盖**，题库已补至 57 道，50 题零覆盖 0；`MATH-ALG` 仍无题库题，但没有评测题的 primary 落在其上；「配不配」已抽 5 道校准题：8 对练 / 7 部分 / 0 不配（报告 §4.3），仍属小样本。③ **运行口径必须说清**：本基线关闭思考链（与生产一致），开启思考链时是错因 78.05%、对错 98%、可用率 94%（3 题截断），两套数字不能混引（报告 §1.2）。④ 错因 73.17% 是同集调参的样本内结果，引用时必须带这句。
>
> **复现只需一条命令**：`python eval_script.py`（无参数即读交付口径缓存 `data/eval_predictions.flash_v022_nothink.json`，输出 30/41 = 73.17%、47/50 = 94.00%）。想比消融或历史口径时再显式 `--predictions data/eval_predictions.<哪个>.json`，各文件含义见 §9 目录树。

## 9. 目录结构

> ✅ 技术栈已定：FastAPI + Vue 3 + SQLite（见 [第 5 节](#技术栈已定稿)）。

```
ai-mistake-diagnoser/
├── README.md
├── .github/               # Issue / PR 模板
├── docs/                  # 契约、词表、规范、回归清单、评测报告
│   ├── api-contract.md    # 诊断服务接口契约（v0.1，2026-12-14 定稿）
│   ├── knowledge-points.md # 知识点词表 v0.1（24 个 code：12 细分 + 12 上位）
│   ├── manual-test.md     # 手工回归清单（37 条）
│   ├── manual-test-20261214.md # 12/14 回归执行记录（37 ✅ / 0 ⚠️ / 0 ❌，K2 修复后）
│   └── eval-report.md     # 真实模型基线（2026-12-14）
├── backend/               # FastAPI 服务
│   ├── app/
│   │   ├── main.py        # 应用入口、路由注册
│   │   ├── api/           # 路由层（diagnose / history / health）
│   │   ├── core/          # 配置、日志、异常处理
│   │   ├── models/        # 数据访问层（SQLite）
│   │   └── services/      # 业务逻辑（含对 ai/ 的调用封装）
│   ├── data/              # 本地 SQLite 数据文件（app.db，不入库）
│   └── requirements.txt
├── ai/                    # CoT 提示词、错因诊断、知识点标签、RAG 检索
│   ├── prompts/           # 版本化提示词
│   ├── pipeline/          # 诊断链路
│   └── rag/               # 检索与词表
├── frontend/              # Vue 3 + Vite
│   ├── src/
│   │   ├── views/         # 录入页、报告页、错题本（列表 + 详情）
│   │   ├── components/    # 报告主体、分步对照、知识点标签、相似题卡片
│   │   └── api/           # 契约封装的请求层
│   └── package.json
├── data/                  # 评测数据（#14）
│   ├── eval_dataset.json  # 50 道评测集，高数 43 + 基础 7（错题 41 / 全对 9）
│   ├── eval_predictions.flash_v022_nothink.json  # 默认/交付口径：flash + v0.2.2 + 关思考链 → 73.17% / 94.00%
│   ├── eval_predictions.flash_v022.json          # 消融：flash + v0.2.2 + 开思考链 → 78.05% / 98.00%
│   ├── eval_predictions.flash.json               # 历史：flash + v0.2.1 → 56.10% / 96.00%
│   ├── eval_predictions_v0.2.2.json              # 消融：chat + v0.2.2 → 75.61% / 96.00%
│   ├── eval_predictions.json                     # 历史：chat + v0.2.1（12-11）→ 58.54% / 92.00%
│   ├── calib_predictions.json # 校准题诊断结果快照（**仅 5 道**，2026-12-10 旧快照；calib-06 只作标注样本，未跑模型）
│   └── samples/           # 标注规范（v0.2）、6 道校准题
├── eval_script.py         # 数据集校验 + 真实模型评测（--run-model / --calibration）
├── tests/                 # 单元测试与用例（126 个）
└── scripts/               # sync-main.sh：里程碑同步（快进 main + 打 tag）；check_doc_numbers.py：README 数字校验（#101）
```

> 📄 **接口契约见 [`docs/api-contract.md`](docs/api-contract.md)**。前后端解耦以此为准：前端可先用契约中的示例响应做 Mock，后端可实现返回假数据的版本。

## 10. 本地运行

### 环境要求

| 依赖 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.11 及以上 | |
| Node.js | 18 及以上（含 npm） | |

> 存储统一使用 SQLite（Python 标准库 `sqlite3`），无需安装任何数据库服务或驱动。

### 后端

```bash
git clone https://github.com/lvyixi1110/ai-mistake-diagnoser.git
cd ai-mistake-diagnoser/backend

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp ../.env.example .env          # 填入模型 API Key（.env 已在 .gitignore 中）
uvicorn app.main:app --reload --port 8000
```

启动后访问 `http://127.0.0.1:8000/api/health`，返回 `{"status":"ok"}` 即正常。
交互式接口文档：`http://127.0.0.1:8000/docs`（FastAPI 自动生成）。

### 前端

```bash
cd ai-mistake-diagnoser/frontend
npm install
npm run dev
```

访问 `http://127.0.0.1:5173`。开发期 Vite 将 `/api` 代理到后端 `8000` 端口，前端代码里直接写 `/api/diagnose` 即可，无需处理跨域。

### 生产形态：单端口同源部署

> ⚠️ **部署/演示机器上先构建前端**：`dist/` 在 `.gitignore` 里，clone 下来是没有的。跳过 `npm run build` 直接起后端，`/api/health` 仍会返回 `ok`，但 `/` 与 `/report` 是 `404 {"detail":"Not Found"}`——启动日志会打一条 `WARNING 前端未构建…` 提醒你（#86）。

前端路由用 `createWebHistory`，构建产物交给后端托管就能只开一个端口：

```bash
cd ai-mistake-diagnoser/frontend && npm run build     # 产出 frontend/dist
cd ../backend && uvicorn app.main:app --port 8000     # 直接访问 http://127.0.0.1:8000
```

- `backend/app/main.py` 检测到 `frontend/dist`（含 `index.html` 与 `assets/`）时自动挂 `StaticFiles`，并把非 `/api` 的未知路径回落到 `index.html`，`/history`、`/report`、`/history/<id>` 直接刷新不再 404
- `dist` 不存在（没跑过 build）时跳过挂载，仍走 Vite 5173 联调，服务照常启动——但会打 `WARNING`，说明页面会 404 而不是「后端没起」
- `dist/index.html` 比 `frontend/src` 旧时也会 `WARNING`（旧产物会让页面缺功能，12-05 踩过一次），看到就去重新 build
- `/api` 前缀**永不**回落 HTML：未命中的接口返回契约形状的 `404 NOT_FOUND`，方法不匹配返回 `405 METHOD_NOT_ALLOWED`（带 `Allow` 头）
- 静态文件路径经规范化后校验必须落在 `dist` 内，`/../../backend/.env` 一类穿越请求拿不到文件（见 `tests/test_spa_deploy.py`）
- **只监听 `127.0.0.1`**（uvicorn 不传 `--host` 时的默认）：本服务无鉴权、无自身限流，演示机别绑 `0.0.0.0` 开到公网（#102）；需要同网段访问时优先用 SSH 端口转发

### 数据库

默认使用 SQLite 单文件存储，数据库文件位于 `data/app.db`，**首次启动会自动建表**，不需要手工执行任何建库语句：

```
sqlite:///./data/app.db
```

- 数据文件存放在 `backend/data/app.db`（相对路径基于后端工作目录），无需额外配置。
- 想查看数据，可用任意 SQLite 客户端（如 DB Browser for SQLite）打开该文件，表 `diagnoses` 由程序自动创建。
- 想改存放位置，设置环境变量 `DATABASE_URL`，例如 `DATABASE_URL=sqlite:////absolute/path/app.db`。

> ⚠️ **从 SQL Server 版本升级过来的本地环境**：早期 `.env` 里写的是 `DATABASE_URL=mssql+pyodbc://localhost/aimd?...`，合并后**必须**改成 `sqlite:///./data/app.db`。沿用旧连接串会让服务**启动即报错**——这是有意设计：早期实现会静默回落到内存库，表现为 `/api/health` 仍返回 `200 ok`，但一调 `/api/diagnose` 就 `500 no such table: diagnoses`，错误信息里没有一个字指向 `.env`。
>
> 原有 SQL Server `aimd` 库里的记录**不会自动迁移**；如果其中有用得上的数据，先导出（`sqlcmd -S localhost -d aimd -Q "SELECT * FROM diagnoses" -o aimd.csv -s,`）再手工导入 SQLite。

### 环境变量

| 变量 | 说明 | 是否必填 |
| --- | --- | --- |
| `LLM_API_KEY` | 大模型服务密钥 | 是（接真实模型时） |
| `LLM_BASE_URL` | OpenAI 兼容端点，换服务商只改这一行 | 是（接真实模型时） |
| `LLM_MODEL` | 模型标识，对应契约 `meta.model` | 是 |
| `LLM_JSON_MODE` | 端点不认 `response_format` 时设 `false`，改由提示词约束 JSON | 否 |
| `LLM_TIMEOUT_SECONDS` | 调用超时，默认 30 | 否 |
| `DATABASE_URL` | SQLite 文件路径，默认 `sqlite:///./data/app.db` | 否 |

> 后端未配置 `LLM_API_KEY` 时应以「假数据模式」启动，直接返回契约中的示例响应——这保证前端同学不必等 AI 侧完成就能开发。
>
> 反向的护栏同样重要：**只要有密钥，就绝不返回演示数据。** M2 接通后 `PIPELINE_READY=True`，链路异常（超时 / 限流 / 模型返回不合规）走 `504` `429` `500`，不会再退回演示结果。`meta.fake_mode` 由结果来源决定，不由「有没有配密钥」决定——否则填上 Key 的瞬间，假数据就会披着真结果的外衣进验收。

### 运行测试

```bash
# 在仓库根目录，先装好后端依赖并激活虚拟环境
pip install -r backend/requirements.txt -r backend/requirements-dev.txt

# 测试固定走 SQLite，无需任何数据库服务
pytest
```

前端 UI 回归**按需**跑、不进 CI：`cd frontend && npm run build && npm run test:ui:k2`（K2 页码越界，18 条断言）。需要一个空库 + 假数据模式的后端（默认 `http://127.0.0.1:8010`）、本机 Chrome/Edge 与 Node ≥ 22；前置条件由脚本自检，说明见 [`docs/manual-test-20261214.md`](docs/manual-test-20261214.md) §三.3。

`tests/test_contract.py` 的作用是**锁住接口契约**：改动响应结构时会先在这里失败，提醒同步更新文档与前端。用例只断言契约允许的形状与内部一致性（例如「有 error_step_no 就必须有 error_type」「首个出错步骤在 steps 里必须标记为 error」），不锁死具体诊断内容。

当前共 **126 个用例（125 passed / 1 skipped）**：`test_contract` 31、`test_ai_pipeline` 22、`test_db` 13、`test_doc_numbers` 18、`test_spa_deploy` 9、`test_eval_script` 11、`test_sample_checks` 6、`test_knowledge_map` 5、`test_diagnose_real` 5、`test_knowledge_vocab` 3、`test_eval_kp_metrics` 3。其中 `test_ai_pipeline` 的 client 系列（截断识别、`thinking` 开关、429 / 5xx / 超时的错误映射）随 #45 增加；`test_db` 直测数据层（幂等 TTL 过期、软删可见性、分页越界、summary 聚合），此前这一层只有经 HTTP 的间接覆盖（#98）；`test_doc_numbers` 直测 README 数字校验脚本本身（分项相加、算术自洽、基线行四项），脚本本体 `scripts/check_doc_numbers.py` 挂在 CI 上——它读的是实测值，所以本文件里的 126、73.17% 这些数字以后不可能再悄悄漂移（#101）；`test_spa_deploy` 用 `tmp_path` 造假 dist，锁住「子路由回落 `index.html`」「`/api/*` 不回落 HTML」「`..` 不越界」「dist 不完整时跳过挂载」四条——`dist/` 在 `.gitignore` 里，这些路径在 CI 中不会被真实构建产物覆盖，只能单独测（#57）。`test_correct_solution_reports_no_error`（全对分支）需要真实链路判定，假数据模式下自动跳过。

### 持续集成

`.github/workflows/ci.yml` 在每次向 `main` / `dev` 提 PR 时跑两个 job、**共三个检查项**（后端矩阵 2 + 前端 1）：

| job | 检查项名称 | 内容 | 失败含义 |
| --- | --- | --- | --- |
| `backend` | `backend / py3.11`、`backend / py3.12` | 装 `requirements.txt` + `requirements-dev.txt`，跑 `pytest` | 契约被改动或接口坏了 |
| `frontend` | `frontend / build` | `npm ci` + `npm run build` | 某个 `.vue` 编译不过，或依赖没锁住 |

> 分支保护里要勾的正是这三个名字（它们由矩阵展开而来，不是 job 名 `backend`）。

CI **不跑 lint**：现阶段三人并行，先保证「能跑通」这个信号可信，加 ruff 会在第一天刷一片红、反而没人看。等 M3 联调完再补。

## 11. 开发计划

**交付截止：2026-12-15**（硬截止，倒排 12 天）。12/15 当天只做验收与演示准备，不再合入新功能。

| 阶段 | 时间 | 主要工作 | 交付物 | 负责人 |
| --- | --- | --- | --- | --- |
| M0 立项与骨架 | 12/04 – 12/05 | 技术栈、接口契约、仓库与协作设施、可运行骨架（**已完成**，tag `v0.1.0`） | 骨架 + 契约 v0.1 | 全员 |
| M1 数据与标注 | 12/05 – 12/09 | 标注规范、三人校准试标、50 道评测集 | `docs/labeling-guide.md`、`data/samples/` | @Wcyy1031（规范）· 全员（标注） |
| M2 AI 核心 | 12/07 – 12/11 | CoT 提示词、错因诊断、知识点标签、RAG 接入 | 接真链路的诊断 API | @Wcyy1031 |
| M3 前后端打通 | 12/10 – 12/13 | 后端接真链路、前端接真实数据、端到端联调 | 可用的 Web 应用 | @Nothing-mash · @lvyixi1110 |
| M4 容错与评测 | 12/12 – 12/14 | 异常与超时容错、交叉测试、四项指标评测 | 评测报告 + 缺陷清单 | @Nothing-mash（容错）· @Wcyy1031（指标） |
| M5 验收与文档 | 12/14 – 12/15 | 缺陷修复、演示材料、文档定稿 | 最终交付物 | 全员 |

阶段之间存在有意重叠（如 M2 与 M1 尾部并行、M3 与 M4 并行），因为三人各自负责的模块可以同时推进。**但两个时间点不能动：**

- **12/09 数据集冻结** —— 之后再改标注，前面跑的评测全部作废
- **12/13 端到端跑通** —— 否则演示没有可展示的东西

> **进度快照（2026-12-14 收尾，按仓库现状；逐条勾选见 [#64](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/64)，总跟踪见 [#35](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/35)）**
>
> **已落地**：骨架与协作设施（M0，tag `v0.1.0`）；**契约 v0.1 已定稿**（三方 review 齐，`a410d25`，#11）；四个页面（录入 / 报告 / 错题本 / 详情）；单端口同源部署（`StaticFiles` + SPA fallback，子路由刷新不再 404，#57）；标注规范 **v0.2** 与 **6 道**校准题（五类错因各 1 道 + 1 道全对样本，#12 · #40 · #42 · #91）；50 题评测集（错题 41 / 全对 9，五类错因均 ≥ 6，#46 · #53）；真实模型基线与提示词 v0.2.2（#49 · #53 · #72 · #73）；**五项指标全部达标**（#17 / #18 已关）；题库 57 道、零覆盖 0（#16 已关）；37 条手工回归 **37 ✅ / 0 ⚠️ / 0 ❌**（#64 第 10 条 / [#35](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/35) 收口，清单 K2 已修）；126 个用例全绿（125 passed / 1 skipped）。
>
> **仍未闭环（均不阻塞 12/15 交付）**：
>
> - **#83** 前端无自动化测试：11 条 + 8 条回归断言脚本在仓库外，CI 只跑 `npm run build`，前端改动仍靠手测清单（K2 的 18 条已入库 `frontend/scripts/`、`npm run test:ui:k2`，#95；其余两组仍在仓库外）
> - **二期清单**：holdout 数据集重提错因分（当前 73.17% 属样本内）、`MATH-ALG` 补题、「配不配」抽样从 5 道扩到 20+、前端数学渲染
>
> 一句话：**主链路、同源部署、五项指标与契约定稿都已成型**；剩下的只有二期技术债（前端自动化），本期已无待修缺陷。

### 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| 50 道题标注延期 | 四项指标失去基准，M4 无法交付 | 12/09 硬冻结；优先把 30 道做扎实，剩余按「只算错因一致率」降级统计 |
| 模型错因判断准确率不达标 | 核心卖点站不住 | 12/10 前跑出基线；不达标就把范围收敛到单一学科（高数），不硬撑全学科 |
| RAG 接入耗时超预期 | 相似题推荐不可用 | 用固定题库 + 关键词检索兜底，向量检索列为二期 |
| 12/15 前来不及全部完成 | 交付不完整 | 优先级排序：诊断主链路 > 报告页 > 错题管理 > 相似题；宁可砍功能不砍质量 |

## 12. 协作方式

**仓库为公开仓库**：任何人都可以阅读代码、Fork 仓库、提交 Issue。但 **Write 权限仅授予团队成员**——需先由仓库所有者发出协作者邀请，成员接受后获得推送权限。

> 外部贡献者请走 Fork + PR 流程，不要在 Issue 中粘贴完整的题面原文（涉及版权，见 [贡献规范](#13-贡献规范)）。

### 分支模型

| 分支 | 用途 | 规则 |
| --- | --- | --- |
| `main` | **可交付快照** | 受保护；**只在里程碑时**快进到 `dev` 并打 tag。平时落后 `dev` 属正常，不代表失控 |
| `dev` | 集成分支 | **所有 PR 的 base**。任何时候都应处于可运行状态；进度以它为准 |
| `feat/<模块>-<简述>` | 新功能，如 `feat/ai-cot-prompt` | 从 `dev` 切出，完成后提 PR 到 `dev` |
| `fix/<简述>` | 缺陷修复，如 `fix/report-timeout` | 同上 |
| `docs/<简述>` | 文档与标注规范 | 同上 |

### 工作流

1. 从最新 `dev` 切出功能分支（`git fetch origin --prune && git switch -c fix/xxx origin/dev`）。
2. 本地自测通过后提交，推送到远端。
3. 发起 PR，**base 选 `dev`**，套用仓库自带的 PR 模板（变更说明 / 自测结论 / 影响面检查），**至少 1 名其他成员 Review 通过**后合并。
4. 只允许 Squash Merge，保持 `dev` 历史线性、一次 PR 一条提交。
5. 到达里程碑时，把 `main` 快进到 `dev` 并打 tag（见下）。

### 里程碑同步 `main`

**什么时候做**：M2 / M3 / M4 各自收尾、每次对老师演示前、12-15 交付前。除此之外**不主动同步**——`main` 落后 `dev` 是设计如此。

```bash
bash scripts/sync-main.sh v0.2.0-m2        # 快进 + 打 tag
```

脚本做两件事：把 `main` 快进到 `dev`（**快进，不产生新提交**），并在同步到的那个提交上打 annotated tag 推上去。手动等价：

```bash
git push origin origin/dev:refs/heads/main
git tag -a v0.2.0-m2 -m "M2 完成：真实诊断链路接通" origin/dev && git push origin refs/tags/v0.2.0-m2
```

三点注意：

- **方向是 `main ← dev`**。写成「把 `dev` 快进到 `main`」是反的：合进 `dev` 之后 `dev` 在前，`dev` 往 `main` 走只能后退。
- 分支保护里 `main` 已开启**必过状态检查**，所以同步前要确认 `dev` 上那次合并的 CI 已经跑绿（通常两分钟内），否则快进会被拒。
- 好处之一：`dev` 永远是 PR 的 base、永远不会成为某个 PR 的 head，仓库开启的「合并后自动删除源分支」就删不到它——这个坑此前踩过三次（合 #21、#26 之后 `dev` 都消失过）。

### 分支保护

| 分支 | 规则 |
| --- | --- |
| `main` | 1 人 approve + 三个必过检查（`backend / py3.11`、`backend / py3.12`、`frontend / build`）+ 禁强推 + 禁删除 |
| `dev` | 同样要求三个必过检查：**红灯的 PR 合不进来** |

> 里程碑同步那一步由管理员直推、不走 PR —— 这不构成绕过评审：评审发生在合入 `dev` 的那个 PR 上，快进只是把同一条提交历史挪到 `main`。
>
> 反过来，**不要对 `main` 直接提 PR**：那样会出现「`dev` 上有、`main` 上没有」的分叉，正是之前反复错位的根源（`dev` 曾四次落后于 `main`）。

### 代码评审关注点

- AI 相关改动：是否引入「直接给答案」的路径、输出字段是否与接口契约一致。
- 后端改动：异常与超时是否有兜底，题库访问是否做参数校验。
- 前端改动：报告页字段缺失/为空时的降级展示。

## 13. 贡献规范

### 提交信息

采用 Conventional Commits：

```
<type>(<scope>): <简短描述>
```

| type | 含义 |
| --- | --- |
| `feat` | 新功能 |
| `fix` | 缺陷修复 |
| `docs` | 文档 |
| `data` | 数据集、标注、样例变更 |
| `refactor` | 重构（不改变外部行为） |
| `test` | 测试用例 |
| `chore` | 构建、依赖、配置 |

示例：`feat(ai): 增加首个错误步骤定位的 CoT 提示词`、`data(labeled): 补充 12 道高数错解题标注`。

### 数据与标注规范

- 错因必须落在五类枚举内（概念混淆 / 公式误用 / 逻辑漏洞 / 计算笔误 / 审题错误），不允许自定义新类别。
- 知识点标签遵循统一词表，新增标签需在 `docs/` 的标注规范中登记后再使用。
- 涉及题目原文的文件注意版权：**过滤受限题源，优先使用开源公开习题**（GitHub、MATH、GSM8K、洛谷、LeetCode 等）；含版权争议的数据不得入库。

### 禁止提交的内容

- 大模型 API Key、`.env` 等凭据文件。
- `data/raw/` 下的原始题面与错解（体积大且可能含版权内容）。
- 未经确认的第三方题库导出文件。

## 14. 沟通安排

| 事项 | 安排 |
| --- | --- |
| 日常沟通 | 待补充（即时通讯群 / 群名） |
| 例会 | 待补充（频率、时间、形式） |
| 任务跟踪 | 本仓库 Issues，已按 M0–M5 建好里程碑；新任务请套用 Issue 模板 |
| 文档存放 | 仓库 `docs/` 目录；讨论结论回写到 Issue 或文档，避免只在聊天里留存 |
| 紧急问题 / 对外联系 | 李奕欣（[@lvyixi1110](https://github.com/lvyixi1110)）· [2147856575@qq.com](mailto:2147856575@qq.com) |

> 团队的约定：**影响接口契约或数据格式的决策，必须在 Issue 中留痕后再动手改代码。**

## 15. 团队分工

团队 3 人，无专职测试，全员参与迭代。

| 成员 | GitHub | 角色 | 主要职责 |
| --- | --- | --- | --- |
| 陈慧祺 | [@Nothing-mash](https://github.com/Nothing-mash) | 后端 | Web 服务、题库存储与接口、联调部署；异常与超时容错 |
| 王成媛 | [@Wcyy1031](https://github.com/Wcyy1031) | AI 核心 | CoT 提示词、错因诊断、知识点标签、RAG；Python 封装 API；主导评测 |
| 李奕欣 | [@lvyixi1110](https://github.com/lvyixi1110) | 前端 + 测试 | 录入与报告页面；编写用例、交叉测试、汇总数据与文档 |

> 需要他人配合的事项，请在 Issue 或 PR 中直接 `@` 对应成员，而不是只写角色或姓名，确保对方能收到通知。

## 16. 待补充事项

以下内容立项书未明确，需在项目推进中补齐。**已于 2026-12-14 全部闭环，本表已无待办**——按本节自己的规则（「逐项闭环后从本表移除」），下面只留闭环结论备查，不再作为待办。

> 进度与分工以 [#35](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/35) 为准；本表只记「需求本身还没定」的事项，不记已完成任务。

| # | 已闭环项 | 结论 | Issue |
| --- | --- | --- | --- |
| 1 | 三项评测指标的目标阈值（知识点一致率、Top-3 命中率、相似题考点匹配度） | 2026-12-14 依 50 题生产基线确认：≥75% / ≥90%（精确 / 含上位）、≥95%、覆盖 ≥75% 且平均 ≥2.0；另两项 2026-12-11 定稿（≥65% / ≥90%）。五项均已达标 | [#17](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/17) |
| 3 | 私有题库的数据来源、规模与初始化方式 | 固定题库 **57 道**（19 个 code × 3），随仓库交付、关键词检索召回；向量检索列二期。覆盖 7 个原无题的上位 code，50 题零覆盖 **12 → 0**（12 是 36 题旧题库的交付口径；同一旧题库下思考链口径为 13；题库补至 57 道后两种口径均为 0，报告 §1.2 是补齐后的数） | [#16](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/16) |
| 4 | 例会时间与日常沟通群 | 联系人已定（李奕欣 2147856575@qq.com）；实际协作以 Issue / PR 评论 + 群聊为主（12-10 至 12-14 的 review 时间戳可查），例会时间未写入仓库 | [#2](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/2) |

> ✅ 已闭环：技术栈（FastAPI + Vue 3 + SQLite，[#1](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/1)）；开发时间表（12/04–12/15 倒排，[#19](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/19)）；开源许可证（MIT，[#8](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/8)）；CI（[#9](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/9)）；**模型与预算**（本期 DeepSeek OpenAI 兼容端点，**交付基线 `deepseek-flash`**，预算 100 元，`LLM_JSON_MODE=true`，[#10](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/10)）；**知识点词表与标注规范**（`docs/knowledge-points.md` + `ai/rag/knowledge_points.json` 双份一致由 `test_knowledge_vocab` 校验，规范 **v0.2**（2026-12-14，三条错因裁决 +#91，[#91](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/91)），[#12](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/12)）。

---

## 附：文档来源

本 README 依据《课程综合项目立项书 · AI错题·解题诊断器》编写。立项书中的分工与功能描述已完整映射到本文档；立项书未覆盖的工程细节（技术栈、时间表、阈值、协作约定等）以「待补充」显式标注，避免协作者误以为已定稿。
