# 知识点词表（v0.1）

诊断结果里的 `knowledge_points[].code` **必须**取自本表，不允许模型自由编造（契约 §2 设计约束 2）。词表覆盖不到时返回 `code: "UNMAPPED"`，并在 `name` 写清具体知识点，作为下一轮扩表的输入。

机器可读副本：[`ai/rag/knowledge_points.json`](../ai/rag/knowledge_points.json)。两份文件由 `tests/test_knowledge_vocab.py` 校验一致性，改一处不改另一处会直接测试失败。

## 命名规则

`学科-主题-细分`，全大写、连字符分隔：

- 学科：`CALC`（高等数学）、`ALG`（线性代数）、`PROB`（概率论）、`DISCRETE`（离散数学）、`MATH`（高中/基础）
- 主题尽量控制在 6 个以内，细分描述具体考点
- **两级标签**：细分 code（如 `CALC-DERIV-CHAIN`）对应题库里的具体题；上位 code（如 `CALC-DERIV`）泛指一类考点，用于承接标注粒度较粗的知识点名。上位 code 在 `ai/rag/knowledge_points.json` 里通过 `children` 指向细分 code，检索时向下展开。

## 词表

| code | 名称 | 别名 | 适用学科 | 定义 |
| --- | --- | --- | --- | --- |
| `CALC-DERIV-EXTREMUM` | 导数与函数最值 | 最值、极值、导数应用、单调性与极值、函数单调性 | 高数 | 用导数求单调区间、极值，并据此求区间最值。 |
| `CALC-CLOSED-INTERVAL` | 闭区间最值定理 | 端点比较、闭区间、闭区间最值、连续函数最值 | 高数 | 闭区间上连续函数的最值必在驻点或端点处取得。 |
| `CALC-DERIV-CHAIN` | 复合函数求导 | 链式法则、复合求导、隐函数求导 | 高数 | 按链式法则由外向内逐层求复合函数的导数。 |
| `CALC-LIMIT-EQUIV` | 等价无穷小 | 等价代换 | 高数 | 用等价无穷小代换化简并计算极限；洛必达、重要极限归上位 `CALC-LIMIT`（#71）。 |
| `CALC-INTEGRAL-SUBST` | 换元积分法 | 凑微分、变量代换 | 高数 | 通过变量代换把积分化为基本积分形式。 |
| `CALC-INTEGRAL-PARTS` | 分部积分法 | 分部积分、定积分计算 | 高数 | 用 $\int u\,dv=uv-\int v\,du$ 处理乘积型积分。 |
| `ALG-MATRIX-RANK` | 矩阵的秩 | 秩、初等变换、线性方程组解的判定 | 线代 | 用初等行变换求秩，并判定线性方程组解的情况。 |
| `ALG-DETERMINANT` | 行列式展开 | 行列式、按行展开、范德蒙德行列式 | 线代 | 按行（列）展开计算行列式，注意代数余子式的符号。 |
| `PROB-CONDITIONAL` | 条件概率 | 条件概率公式、独立性 | 概率 | 在已知事件发生的条件下计算另一事件的概率。 |
| `PROB-BAYES` | 全概率与贝叶斯公式 | 全概率、贝叶斯、逆概 | 概率 | 由 $P(\text{结果}\mid\text{原因})$ 反推 $P(\text{原因}\mid\text{结果})$。 |
| `DISCRETE-INDUCTION` | 数学归纳法 | 归纳、第二数学归纳法 | 离散 | 以归纳假设证明与自然数有关的命题。 |
| `DISCRETE-GRAPH-EULER` | 欧拉图与一笔画 | 欧拉回路、一笔画、图的连通性 | 离散 | 判定欧拉回路/一笔画及图的连通性条件。 |
| `CALC-LIMIT` | 极限计算 | 极限、极限运算、洛必达、洛必达法则、重要极限 | 高数 | 求极限的通用考点；`children` 含 `CALC-LIMIT-EQUIV`。 |
| `CALC-DERIV` | 导数计算 | 导数定义、导数几何意义、切线方程、可导性、左右导数、高阶导数、乘积求导法则、对数求导法、幂指函数、指数函数导数 | 高数 | 泛指求导与导数应用前的计算环节；`children` 含 `CALC-DERIV-CHAIN`。 |
| `CALC-DEF-INTEGRAL` | 定积分 | 牛顿-莱布尼茨公式、基本积分公式、奇偶函数积分 | 高数 | 定积分的计算与性质；`children` 含换元、分部两个细分 code。 |
| `CALC-INDEF-INTEGRAL` | 不定积分 | — | 高数 | 不定积分计算；`children` 含换元、分部两个细分 code。 |
| `CALC-IMPROPER` | 反常积分 | 广义积分 | 高数 | 无穷区间或无界函数的积分；一期无细分 code。 |
| `CALC-SERIES` | 级数 | 级数收敛必要条件、等比级数求和、交错级数、莱布尼茨判别法、泰勒展开 | 高数 | 数项级数收敛判别与求和；一期无细分 code。 |
| `CALC-ODE` | 微分方程 | 一阶线性微分方程、二阶常系数齐次线性微分方程 | 高数 | 一阶线性与二阶常系数齐次方程的求解；一期无细分 code。 |
| `CALC-MULTIVAR` | 多元函数微分 | 偏导数、全微分 | 高数 | 偏导数、全微分与多元函数微分法；一期无细分 code。 |
| `MATH-FUNC` | 函数与定义域 | 函数定义域、定义域、绝对值函数、绝对值方程、奇偶性、二次函数、对数函数 | 高中/基础 | 函数定义域、奇偶性与绝对值等基础性质；一期无细分 code。 |
| `MATH-INEQ` | 不等式 | 均值不等式 | 高中/基础 | 不等式证明与最值；一期无细分 code。 |
| `MATH-PROOF` | 证明方法 | 反证法、分类讨论 | 高中/基础 | 反证法、分类讨论等通用证明方法；一期无细分 code。 |
| `MATH-ALG` | 代数变形 | 因式分解、三角恒等式、降幂公式 | 高中/基础 | 因式分解、三角恒等变形等代数技巧；一期无细分 code。 |

> **题库覆盖（一期）**：`CALC-SERIES`、`CALC-MULTIVAR`、`CALC-IMPROPER`、`CALC-ODE`、`MATH-FUNC`、`MATH-INEQ`、`MATH-PROOF`、`MATH-ALG` 这 8 个上位 code **题库暂无对应题**（前 7 个合计承载 16 道评测题的 primary），相似题会返回 0，本期只用于标注语义；其余 16 个 code（12 个细分 + `CALC-LIMIT` / `CALC-DERIV` / `CALC-DEF-INTEGRAL` / `CALC-INDEF-INTEGRAL`）展开后均有题，每考点 ≥ 3 道。

## 维护流程

1. 新增一个 code：先改本表 → 再改 `ai/rag/knowledge_points.json` → 跑 `pytest tests/test_knowledge_vocab.py`
2. 别名用于「模型给了中文名、但 code 没对齐」时的反查（`ai/schema.py::match_vocab`），常见同义词尽量补上
3. 新增上位 code：在 JSON 里写 `children`（只能指向已存在的细分 code，只支持一级），检索会向下展开；`tests/test_knowledge_map.py` 校验 children 有效，并钉住 50 题 gold 的 primary 映射 ≥ 45/50
4. 一期只覆盖高数为主；物理、化学的 code 等真实样本进来再扩，避免先造一堆用不上的标签