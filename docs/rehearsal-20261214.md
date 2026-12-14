# 演示机彩排记录 · 2026-12-14

> 目的：按 `docs/manual-test.md` §六 第 3 条「干净机器」的要求，脱离开发机已有环境，从 tag 重建一遍，验证交付路径 **clone → 装依赖 → 构建前端 → 真 key 启动 → 端到端** 是否可复现。
> 版本：**v0.2.1**（`d68fd39`，= `main` = `dev`）。执行时间：12-14 15:35–15:45，单机进行。

---

## 一、干净环境怎么建的

| 步骤 | 命令 | 结果 |
| --- | --- | --- |
| 拉代码 | `git clone --depth 1 --branch v0.2.1 <repo>` | 检出 `d68fd39`，`git describe` = `v0.2.1` |
| 确认「干净」 | `ls -a` / `ls frontend/dist` | **无** `.env`、**无** `frontend/dist`、**无** `backend/.venv` —— 全部要靠文档步骤生成 |
| 后端依赖 | `python -m venv .venv && pip install -r requirements.txt` | Python 3.13.14；fastapi 0.115.6 / pydantic 2.10.4 / httpx 0.28.1 |
| 前端依赖 | `npm ci` | 36 个包，4s |
| 前端构建 | `npm run build` | 852ms，产出 `dist/index.html` + `assets/*` |
| 启动 | `uvicorn app.main:app --port 8030`（key 走环境变量，不落盘） | 单端口同源，前端由后端托管 |

> 密钥未写进仓库或文件，只在启动命令里以环境变量注入；`LLM_THINKING_DISABLED=true`、`LLM_TIMEOUT_SECONDS=30`，与生产口径一致。

## 二、启动与静态托管

| 检查 | 结果 |
| --- | --- |
| `/api/health` | `{"status":"ok","pipeline_ready":true,"fake_mode":false,"model":"deepseek-flash","prompt_version":"v0.2.2"}` |
| `/`（前端首页） | 200 |
| `/report`（SPA fallback） | 200（刷新不 404） |

## 三、真实链路

**离线冒烟（`scripts/smoke_real.py`）**：真实调用一次，695 tokens（prompt 461 / completion 234，命中缓存 128）。

- 结论：只比较驻点与右端点，漏算左端点 `f(-1)=6`，最大值应为 6；
- 知识点：`CALC-CLOSED-INTERVAL`（primary, 0.95）+ `CALC-DERIV-EXTREMUM`（0.7）；
- 步骤对照 2 步，第 2 步标错并给出差异；
- 相似题 3 道（`CALC-CLOSED-INTERVAL` easy、`CALC-DERIV-EXTREMUM` medium、`CALC-CLOSED-INTERVAL` medium）。

**浏览器端到端（无头 Chrome + CDP，同一实例）**：16 项断言全 PASS。

| # | 检查 | 结果 |
| --- | --- | --- |
| 1 | #7 填一半刷新后回填 | PASS |
| 2 | 真实诊断返回、不白屏不卡死 | PASS（近 `2.2s`） |
| 3 | 报告页显示「存在错误」 | PASS |
| 4 | 给出首个出错步骤 | PASS（第 2 步） |
| 5 | 无假数据黄条 | PASS |
| 6 | 知识点区块有内容 | PASS |
| 7 | 相似题 3 道 | PASS |
| 8 | `meta.fake_mode=false`、`model=deepseek-flash`、`prompt_version=v0.2.2` | PASS |
| 9 | 契约字段齐全（`verdict` / `steps` / `knowledge_points` / `similar_questions` / `meta`） | PASS |
| 10 | 相似题 3 道且都带 `knowledge_point` + `difficulty` | PASS |
| 11 | 知识点 ≤3 且首项为 `CALC-CLOSED-INTERVAL` | PASS |
| 12 | 错题本出现该条记录 | PASS |
| 13 | 详情页可打开并渲染 | PASS（`/history/dg_2026...`） |
| 14 | #16 相似题为空时区块保留 | PASS（拦截把 `similar_questions` 置空，页面显示「这道题暂未匹配到相关练习题…」+「暂无匹配」） |
| 15 | #30 页面已加载后**真的停掉后端进程**再提交 | PASS（`NETWORK_ERROR`） |
| 16 | 同一场景输入仍保留在页面上 | PASS |

彩排过程在干净库里留下 4 条诊断记录（含 1 次脚本误触发的重跑，见 §五），均为彩排数据。

## 四、两条发现（不阻塞交付，建议顺手处理）

### 4.1 忘构建前端时，没有明确提示

删掉 `frontend/dist` 再起服务：`/api/health` 仍然返回 `status: ok`，但 `/` 与 `/report` 都是

```
404 {"detail":"Not Found"}
```

也就是说「服务是健康的、页面是 404」，演示机上极易误判为「后端没起/端口错」。

- 建议：启动时检查 `frontend/dist/index.html` 是否存在，缺了就 `WARNING 前端未构建，/ 会 404（先 npm run build）`，与现有「未配置 LLM_API_KEY → 假数据模式」的告警同级；
- 兜底：README 部署段把「clone 后先 `npm run build`」写成加粗首条（现在只在目录树与 §六 的记录里提过）。
- 缺陷已登记 **#86**，**已修（PR #88）**：`mount_spa()` 缺 dist 时打 `WARNING 前端未构建：… / 与 /report 会返回 404（/api 不受影响）… 先 cd frontend && npm run build`；`dist/index.html` 比 `frontend/src` 旧时另打一条「可能过期」告警（1s 容差防同秒误报）。README 部署段同时把「先构建前端」提成置顶提醒。
- 复验：临时移走 `dist` 起服务 → 出现上述 WARNING；`touch` 一个 `.vue` 再起 → 出现「旧约 7239 秒」告警；重新 `npm run build` 后两条都不再出现。自动化用例见 `tests/test_spa_deploy.py` 新增 3 条。

### 4.2 无 key 时的两条路径

- `scripts/smoke_real.py`：缺变量时直接退出并列出三个必填项 + 示例，报错清晰；
- `uvicorn` 起服务：只打一条 `WARNING 未配置 LLM_API_KEY，服务以【假数据模式】启动`，接口仍 `ok`、`fake_mode=true`，界面顶部有黄条（清单第 10 条覆盖）。

结论：演示前**先看 `/api/health` 的 `fake_mode`**，比看日志可靠。

## 五、脚本侧的坑（记录，不影响产品）

CDP 驱动里 `fetch(...)` 必须 `awaitPromise=True`，否则 `Runtime.evaluate` 拿到的是 Promise 对象，被判成「请求失败」，会得出「服务已停」的错误结论。第一次跑 #30 正因此**在服务还活着时**误触发了一次真实诊断（白烧一次 token，库里多的一条记录即由此而来）。修好后重跑通过。

## 六、范围说明

本次是「安装 + 端到端 + 4 个高风险条目（#7 / #16 / #30 / 真 key 链路）」的彩排子集，**不是 37 条全量**；全量 37 条已于 12-14 跑过（见 `docs/manual-test-20261214.md`，36 ✅ / 1 ⚠️ / 0 ❌；那 1 ⚠️ 是清单 K2，已于同日修复，见该文件 §三.3）。

演示前建议在演示机上：`/api/health` 确认 `fake_mode=false` → 首页能开 → 真题走一遍 → 第 30 条（停后端）与第 16 条（空相似题）各手点一次。
