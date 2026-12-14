# data/samples —— 评测样例与标注

本目录是四项评测指标（README 第 8 节）的唯一基准。字段口径见 [`docs/labeling-guide.md`](../../docs/labeling-guide.md)，错因枚举见 [`docs/api-contract.md`](../../docs/api-contract.md) §2，知识点 code 见 [`docs/knowledge-points.md`](../../docs/knowledge-points.md)。

## 目录结构

```
data/samples/
├── README.md                 # 本文件
├── schema.json               # 单条记录的 JSON Schema（字段、枚举、必填）
├── calibration/
│   ├── calib-set.jsonl       # 6 道校准题（五类错因各 1 道 + 1 道全对样本），含参考答案，冻结
│   └── calib-blind.jsonl     # 同 6 题，去掉 label 与 note，试标时用这份
├── trial/                    # 各人试标结果，各自一个文件
│   └── anno-<github>.jsonl   # 看过答案之后才标的，加 -nonblind 后缀
└── eval-50.jsonl             # 50 道评测集，12/09 冻结后生成
```

## 一条记录长什么样

一行一条 JSON，UTF-8 无 BOM。最小示例：

```json
{"id":"q001","source":{"name":"MATH","ref":"algebra/1234"},"subject":"math","topic":"高数","question":{"text":"求 ..."},"student_answer":{"text":"...","final_answer":"..."},"label":{"is_correct":false,"error_step_no":2,"error_type":"formula_misuse","secondary_types":[],"knowledge_points":["ALG-DETERMINANT"],"step_total":3},"note":"","annotator":"Wcyy1031","annotated_at":"2026-12-07"}
```

要点：

- `knowledge_points` 按重要性排序，**第一个就是 primary**；只能填词表里的 code，词表没有就填 `UNMAPPED` 并在 `note` 写清具体知识点。
- 全对样本：`is_correct: true`，`error_type` 与 `error_step_no` 为 `null`，`secondary_types` 为 `[]`。
- `error_step_no` 不能超过 `step_total`；步骤怎么切见规范 §2。

## 怎么用

标注前先通读规范，再按下面的顺序做：

1. 复制 `calibration/calib-blind.jsonl` 到 `trial/anno-<你的GitHub名>.jsonl`。这份已经只剩题面与错解，**没有 `label`，也没有写着正确答案的 `note`**；把你判的结果补成 `label`（六个字段）加 `note`、`annotator`、`annotated_at`；
2. 独立标完 6 道再对答案，别中途翻 `calibration/calib-set.jsonl`——那份带参考答案（6 道里有 1 道是全对样本 `calib-06`，别漏标）；
3. 跑校验，确认格式没问题：

```bash
python scripts/check_samples.py data/samples/trial/anno-yourname.jsonl
```

4. 对齐会上比对两人结果：

```bash
python scripts/check_samples.py data/samples/trial/anno-a.jsonl --compare data/samples/trial/anno-b.jsonl
```

脚本会打印错因一致率、首错步骤一致率、primary 知识点一致率、知识点交集率，并列出分歧题号。交集率的分母取每题两人中写得较多的那个，不是常数 3——只写 1 个知识点且相同就算 100%。

## 两条硬约定

- **`calib-blind.jsonl` 过不了 `check_samples.py` 的校验**，因为它没有 `label`、不满足 schema。这是设计如此：它是标注的输入，不是产出，别拿它去跑校验。
- **看过参考答案之后才标的，文件名必须加 `-nonblind`**（如 `anno-lvyixi1110-nonblind.jsonl`）。这类文件只能用来演示字段与流程，**不得参与一致率统计**——算进去会把一致率做虚，而试标门槛正是靠这个数字判断口径对不对齐。

## 门槛

- 试标 6 题（5 道错解 + 1 道全对样本 `calib-06`）：错因一致率 ≥ 4/5、primary 知识点一致率 ≥ 4/5，才算口径对齐，可以开标 50 题。
  - 错因的分母仍是 **5 道错解**，不是 6——这与报告口径一致（报告 §1 的错因一致率只统计人工判错的题，全对样本不参与）。
  - 全对样本单独看一条：`calib-06` 必须判成 `is_correct: true`（`error_type` / `error_step_no` 为 `null`）。判成错题说明「全对分支」的口径没对齐，和错因一致率是两件事。
- 50 题阶段三人两两算 Cohen's κ：错因 κ < 0.6 先补规范，不硬标。

## 提交与冻结

- 提交信息用 `data(samples): ...`，例如 `data(samples): 补充 12 道高数错解题标注`。
- 题面来源必须可追溯（`source.name` / `source.ref`），受限题源一律不收。
- 12/09 冻结 `eval-50.jsonl` 并打 `data-v1.0` tag；冻结后不动本期基准，新题进二期数据集。