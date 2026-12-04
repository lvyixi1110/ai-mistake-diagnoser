# AI 错题 · 解题诊断器

> 输入「原题 + 学生的错解」，由 AI 定位首个思维卡点，输出错因诊断、知识点标签、对照分步解析与同类习题——不止判对错，而是让用户在错题里真正学会。

[![Status](https://img.shields.io/badge/status-立项阶段-yellow)]() [![Version](https://img.shields.io/badge/version-v0.1%20(一期)-blue)]() [![Visibility](https://img.shields.io/badge/repository-public-brightgreen)]() [![License](https://img.shields.io/badge/license-MIT-green)](LICENSE) [![CI](https://github.com/lvyixi1110/ai-mistake-diagnoser/actions/workflows/ci.yml/badge.svg)](https://github.com/lvyixi1110/ai-mistake-diagnoser/actions/workflows/ci.yml)

| 仓库信息 | 内容 |
| --- | --- |
| 地址 | https://github.com/lvyixi1110/ai-mistake-diagnoser |
| 可见性 | 公开（public）—— 任何人可阅读、Fork、提 Issue；写入权限仅限团队成员 |
| 协作者 | @Nothing-mash（陈慧祺）、@Wcyy1031（王成媛）、@lvyixi1110（李奕欣） |
| 默认分支 | `main`（受保护，仅接受 PR 合并） |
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

> 具体模型选型、提示词工程细节与检索方案见 `docs/`（**待补充**）。

### 技术栈（已定稿）

| 层 | 选型 | 版本建议 | 选择理由 |
| --- | --- | --- | --- |
| 后端 | **FastAPI** | Python 3.11+ / FastAPI 0.115+ | 原生 `async`，LLM 调用是长耗时 IO，异步避免阻塞；Pydantic 入参校验可直接落地契约里的字段约束 |
| 前端 | **Vue 3** + Vite | Vue 3.5+ / Vite 6+ | 组合式 API 适合报告页这类数据驱动的多模块渲染；Vite 启动快，开发期热更新体验好 |
| 存储 | **SQL Server 2022** + `pyodbc` | SQL Server 2019/2022 · ODBC Driver 18 | 课程环境的既定要求，三人本机均已安装；可以直接用 SSMS 看表、演示事务与查询计划 |
| 存储（测试） | SQLite | `sqlite3` 标准库 | 仅用于单元测试与 CI，做到「不装数据库也能跑 pytest」 |
| 服务通信 | REST / JSON | — | 见 [`docs/api-contract.md`](docs/api-contract.md) |

**为什么保留两套方言**：业务查询共用同一份 SQL，差异只在 DDL 与分页语法，集中在 `backend/app/models/db.py` 一处。这样新成员不必先配好 SQL Server 才能跑测试，CI 也不用为跑 9 条用例起一个数据库容器。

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

## 7. 交付成果

| 交付物 | 说明 |
| --- | --- |
| B/S 架构 Web 应用 | 题目录入页 + 可视化诊断报告页，可本地部署运行 |
| AI 诊断服务 | Python 封装的诊断 API（错因、标签、解析、相似题） |
| 标注测试集 | 50 道题，配套人工标注的错因与知识点 |
| 评测报告 | 按第 8 节四项指标出具的评测结果 |
| 项目文档 | 立项书、接口文档、标注规范、使用说明 |

## 8. 测试与评价方法

以 50 道人工标注题作为基准集，评测四项指标：

| 指标 | 含义 | 目标值 |
| --- | --- | --- |
| AI 错因辨别与人工评审一致率 | AI 判定的错因类别与人工评审结论的一致程度 | 待补充 |
| AI 与人工标注一致率 | 知识点标签与人工标注的吻合度 | 待补充 |
| 知识点 Top-3 命中率 | 人工标注知识点出现在 AI 返回前 3 个标签中的比例 | 待补充 |
| 相似题考点匹配度 | 推荐习题与目标考点的匹配程度 | 待补充 |

> 上述指标的通过阈值立项书未给出，需在评测方案定稿时补齐（见 [待补充事项](#16-待补充事项)）。

## 9. 目录结构

> ✅ 技术栈已定：FastAPI + Vue 3 + SQL Server（见 [第 5 节](#技术栈已定稿)）。

```
ai-mistake-diagnoser/
├── README.md
├── .github/               # Issue / PR 模板
├── docs/                  # 立项书、接口契约、标注规范、评测报告
│   └── api-contract.md    # 诊断服务接口契约（v0.1 草案）
├── backend/               # FastAPI 服务
│   ├── app/
│   │   ├── main.py        # 应用入口、路由注册
│   │   ├── api/           # 路由层（diagnose / history / health）
│   │   ├── core/          # 配置、日志、异常处理
│   │   ├── models/        # 数据访问层（SQL Server / SQLite 双方言）
│   │   └── services/      # 业务逻辑（含对 ai/ 的调用封装）
│   ├── data/              # 本地 SQLite 运行文件（测试用，不入库）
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
├── data/
│   ├── raw/               # 原始题目与错解（不入版本库）
│   ├── labeled/           # 人工标注的错因与知识点
│   └── samples/           # 50 道评测样例
├── tests/                 # 单元测试与用例
└── scripts/               # 评测脚本、数据处理脚本
```

> 📄 **接口契约见 [`docs/api-contract.md`](docs/api-contract.md)**。前后端解耦以此为准：前端可先用契约中的示例响应做 Mock，后端可实现返回假数据的版本。

## 10. 本地运行

### 环境要求

| 依赖 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.11 及以上 | |
| Node.js | 18 及以上（含 npm） | |
| SQL Server | 2019 / 2022 | 开发与演示使用；**Windows 身份验证即可，无需建账号**。仅当 `DATABASE_URL` 指向 mssql 时需要 |
| ODBC Driver 18 for SQL Server | 18.x | 随 SQL Server 或 SSMS 一起安装，`pyodbc` 依赖它。同上，仅 SQL Server 需要 |

> 只想跑单元测试的话，SQL Server、ODBC 驱动、`pyodbc` **都不是必需的**——测试固定走 SQLite，
> 依赖里已经把 `pyodbc` 拆到 `requirements-mssql.txt`，所以 `pip install -r requirements.txt`
> 在任何机器（含 Linux CI）上都能装上。

### 后端

```bash
git clone https://github.com/lvyixi1110/ai-mistake-diagnoser.git
cd ai-mistake-diagnoser/backend

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 连 SQL Server 才需要这一行（多装一个 pyodbc）；只用 SQLite 可跳过
pip install -r requirements-mssql.txt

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

### 数据库

默认连本机 SQL Server 的 `aimd` 库，**首次启动会自动建库建表**，不需要手工执行 `CREATE DATABASE`：

```
mssql+pyodbc://localhost/aimd?driver=ODBC+Driver+18+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes
```

- 认证方式：默认 **Windows 身份验证**，用当前 Windows 账号登录，不必配 sa 密码。
- 想用 SQL 账号，把 URL 改成 `mssql+pyodbc://sa:密码@localhost:1433/aimd?...`。
- 验证是否连通：`SELECT DB_NAME()` 应返回 `aimd`，表 `diagnoses` 由程序自动创建，也可直接用 SSMS 打开查看。

> ⚠️ **连接串里的 SERVER 必须写 `localhost` 或 `.`**，写成 `127.0.0.1` 会报 `不能产生 SSPI 上下文 (-2146893040)`——这是 SPN 解析问题，不是密码错。

### 环境变量

| 变量 | 说明 | 是否必填 |
| --- | --- | --- |
| `LLM_API_KEY` | 大模型服务密钥 | 是（接真实模型时） |
| `LLM_BASE_URL` | OpenAI 兼容端点，换服务商只改这一行 | 是（接真实模型时） |
| `LLM_MODEL` | 模型标识，对应契约 `meta.model` | 是 |
| `LLM_JSON_MODE` | 端点不认 `response_format` 时设 `false`，改由提示词约束 JSON | 否 |
| `LLM_TIMEOUT_SECONDS` | 调用超时，默认 30 | 否 |
| `DATABASE_URL` | 默认指向本机 SQL Server 的 `aimd` 库；改 `sqlite:///./data/app.db` 可切回 SQLite | 否 |

> 后端未配置 `LLM_API_KEY` 时应以「假数据模式」启动，直接返回契约中的示例响应——这保证前端同学不必等 AI 侧完成就能开发。
>
> 反向的护栏同样重要：**只要有密钥，就绝不返回演示数据。** M2 接通后 `PIPELINE_READY=True`，链路异常（超时 / 限流 / 模型返回不合规）走 `504` `429` `500`，不会再退回演示结果。`meta.fake_mode` 由结果来源决定，不由「有没有配密钥」决定——否则填上 Key 的瞬间，假数据就会披着真结果的外衣进验收。

### 运行测试

```bash
# 在仓库根目录，先装好后端依赖并激活虚拟环境
# 不需要 pyodbc —— 测试固定走 SQLite，这也是 CI 用的同一条命令
pip install -r backend/requirements.txt -r backend/requirements-dev.txt

# 默认走 SQLite，无需 SQL Server（CI 与新成员用这条）
pytest

# 想验证 SQL Server 方言：先装驱动，再覆盖连接串
pip install -r backend/requirements-mssql.txt
DATABASE_URL="mssql+pyodbc://localhost/aimd_test?driver=ODBC+Driver+18+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes" pytest
```

`tests/test_contract.py` 的作用是**锁住接口契约**：改动响应结构时会先在这里失败，提醒同步更新文档与前端。用例只断言契约允许的形状与内部一致性（例如「有 error_step_no 就必须有 error_type」「首个出错步骤在 steps 里必须标记为 error」），不锁死具体诊断内容。同一套用例在两种数据库方言下都应通过（假数据模式下 14 passed / 1 skipped，全对分支的用例待真链路接入后启用）。

### 持续集成

`.github/workflows/ci.yml` 在每次向 `main` / `dev` 提 PR 时跑两个 job、**共三个检查项**（后端矩阵 2 + 前端 1）：

| job | 检查项名称 | 内容 | 失败含义 |
| --- | --- | --- | --- |
| `backend` | `backend / py3.11`、`backend / py3.12` | 装 `requirements.txt` + `requirements-dev.txt`（不装 pyodbc），跑 `pytest` | 契约被改动或接口坏了 |
| `frontend` | `frontend / build` | `npm ci` + `npm run build` | 某个 `.vue` 编译不过，或依赖没锁住 |

> 分支保护里要勾的正是这三个名字（它们由矩阵展开而来，不是 job 名 `backend`）。

CI **不跑 lint**：现阶段三人并行，先保证「能跑通」这个信号可信，加 ruff 会在第一天刷一片红、反而没人看。等 M3 联调完再补。

## 11. 开发计划

**交付截止：2026-12-15**（硬截止，倒排 12 天）。12/15 当天只做验收与演示准备，不再合入新功能。

| 阶段 | 时间 | 主要工作 | 交付物 | 负责人 |
| --- | --- | --- | --- | --- |
| M0 立项与骨架 | 12/04 – 12/05 | 技术栈、接口契约、仓库与协作设施、可运行骨架（主体已完成） | 骨架 + 契约 v0.1 | 全员 |
| M1 数据与标注 | 12/05 – 12/09 | 标注规范、三人校准试标、50 道评测集 | `docs/labeling-guide.md`、`data/samples/` | @Wcyy1031（规范）· 全员（标注） |
| M2 AI 核心 | 12/07 – 12/11 | CoT 提示词、错因诊断、知识点标签、RAG 接入 | 接真链路的诊断 API | @Wcyy1031 |
| M3 前后端打通 | 12/10 – 12/13 | 后端接真链路、前端接真实数据、端到端联调 | 可用的 Web 应用 | @Nothing-mash · @lvyixi1110 |
| M4 容错与评测 | 12/12 – 12/14 | 异常与超时容错、交叉测试、四项指标评测 | 评测报告 + 缺陷清单 | @Nothing-mash（容错）· @Wcyy1031（指标） |
| M5 验收与文档 | 12/14 – 12/15 | 缺陷修复、演示材料、文档定稿 | 最终交付物 | 全员 |

阶段之间存在有意重叠（如 M2 与 M1 尾部并行、M3 与 M4 并行），因为三人各自负责的模块可以同时推进。**但两个时间点不能动：**

- **12/09 数据集冻结** —— 之后再改标注，前面跑的评测全部作废
- **12/13 端到端跑通** —— 否则演示没有可展示的东西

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
| `main` | 稳定可运行版本 | 受保护，禁止直接推送，只接受 PR 合并 |
| `dev` | 集成分支 | 各功能分支先合入 `dev`，阶段验收后再合并 `main` |
| `feat/<模块>-<简述>` | 新功能，如 `feat/ai-cot-prompt` | 从 `dev` 切出，完成后提 PR |
| `fix/<简述>` | 缺陷修复，如 `fix/report-timeout` | 同上 |
| `docs/<简述>` | 文档与标注规范 | 同上 |

### 工作流

1. 从最新 `dev` 切出功能分支。
2. 本地自测通过后提交，推送到远端。
3. 发起 PR，套用仓库自带的 PR 模板（变更说明 / 自测结论 / 影响面检查），**至少 1 名其他成员 Review 通过**后合并。
4. 只允许 Squash Merge，保持 `dev` 历史线性、一次 PR 一条提交。

### 分支保护

`main` 已开启保护：禁止直接推送、禁止强推与删除、合并前需 1 人 approve。所有改动必须经 PR 进入。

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

以下内容立项书未明确，需在项目推进中补齐。**已全部转为 Issue 跟踪**，逐项闭环后从本表移除。

| # | 待补充项 | 影响范围 | 责任方 | Issue |
| --- | --- | --- | --- | --- |
| 1 | 四项评测指标的目标阈值 | 验收标准 | @Wcyy1031 | [#17](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/17) |
| 2 | 大模型服务商与模型版本、调用预算 | 技术方案、成本 | @Wcyy1031 | [#10](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/10) |
| 3 | 私有题库的数据来源、规模与初始化方式 | RAG 方案 | @Wcyy1031 | [#16](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/16) |
| 4 | 知识点统一词表与标注规范细则 | 数据标注、标签一致性 | @Wcyy1031 | [#12](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/12) |
| 5 | 例会时间与日常沟通群（联系人已定：李奕欣 2147856575@qq.com） | 沟通安排 | @lvyixi1110 | [#2](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/2) |

> ✅ 已闭环：技术栈（FastAPI + Vue 3 + SQL Server，测试用 SQLite，[#1](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/1)）；开发时间表（12/04–12/15 倒排，[#19](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/19)）；开源许可证（MIT，[#8](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/8)）；CI 与依赖拆分（[#9](https://github.com/lvyixi1110/ai-mistake-diagnoser/issues/9)）。

---

## 附：文档来源

本 README 依据《课程综合项目立项书 · AI错题·解题诊断器》编写。立项书中的分工与功能描述已完整映射到本文档；立项书未覆盖的工程细节（技术栈、时间表、阈值、协作约定等）以「待补充」显式标注，避免协作者误以为已定稿。
