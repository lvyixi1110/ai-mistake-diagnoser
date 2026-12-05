# 知识点词表（v0.1）

诊断结果里的 `knowledge_points[].code` **必须**取自本表，不允许模型自由编造（契约 §2 设计约束 2）。词表覆盖不到时返回 `code: "UNMAPPED"`，并在 `name` 写清具体知识点，作为下一轮扩表的输入。

机器可读副本：[`ai/rag/knowledge_points.json`](../ai/rag/knowledge_points.json)。两份文件由 `tests/test_knowledge_vocab.py` 校验一致性，改一处不改另一处会直接测试失败。

## 命名规则

`学科-主题-细分`，全大写、连字符分隔：

- 学科：`CALC`（高等数学）、`ALG`（线性代数）、`PROB`（概率论）、`DISCRETE`（离散数学）
- 主题尽量控制在 6 个以内，细分描述具体考点

## 词表

| code | 名称 | 别名 | 适用学科 | 定义 |
| --- | --- | --- | --- | --- |
| `CALC-DERIV-EXTREMUM` | 导数与函数最值 | 最值、极值、导数应用、单调性与极值 | 高数 | 用导数求单调区间、极值，并据此求区间最值。 |
| `CALC-CLOSED-INTERVAL` | 闭区间最值定理 | 端点比较、闭区间、连续函数最值 | 高数 | 闭区间上连续函数的最值必在驻点或端点处取得。 |
| `CALC-DERIV-CHAIN` | 复合函数求导 | 链式法则、复合求导、隐函数求导 | 高数 | 按链式法则由外向内逐层求复合函数的导数。 |
| `CALC-LIMIT-EQUIV` | 等价无穷小 | 极限、等价代换、洛必达 | 高数 | 用等价无穷小（或洛必达）化简并计算极限。 |
| `CALC-INTEGRAL-SUBST` | 换元积分法 | 凑微分、变量代换、不定积分 | 高数 | 通过变量代换把积分化为基本积分形式。 |
| `CALC-INTEGRAL-PARTS` | 分部积分法 | 分部积分、定积分计算 | 高数 | 用 $\int u\,dv=uv-\int v\,du$ 处理乘积型积分。 |
| `ALG-MATRIX-RANK` | 矩阵的秩 | 秩、初等变换、线性方程组解的判定 | 线代 | 用初等行变换求秩，并判定线性方程组解的情况。 |
| `ALG-DETERMINANT` | 行列式展开 | 行列式、按行展开、范德蒙德行列式 | 线代 | 按行（列）展开计算行列式，注意代数余子式的符号。 |
| `PROB-CONDITIONAL` | 条件概率 | 条件概率公式、独立性 | 概率 | 在已知事件发生的条件下计算另一事件的概率。 |
| `PROB-BAYES` | 全概率与贝叶斯公式 | 全概率、贝叶斯、逆概 | 概率 | 由 $P(\text{结果}\mid\text{原因})$ 反推 $P(\text{原因}\mid\text{结果})$。 |
| `DISCRETE-INDUCTION` | 数学归纳法 | 归纳、第二数学归纳法 | 离散 | 以归纳假设证明与自然数有关的命题。 |
| `DISCRETE-GRAPH-EULER` | 欧拉图与一笔画 | 欧拉回路、一笔画、图的连通性 | 离散 | 判定欧拉回路/一笔画及图的连通性条件。 |

## 维护流程

1. 新增一个 code：先改本表 → 再改 `ai/rag/knowledge_points.json` → 跑 `pytest tests/test_knowledge_vocab.py`
2. 别名用于「模型给了中文名、但 code 没对齐」时的反查（`ai/schema.py::match_vocab`），常见同义词尽量补上
3. 一期只覆盖高数为主；物理、化学的 code 等真实样本进来再扩，避免先造一堆用不上的标签