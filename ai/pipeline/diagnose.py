"""诊断链路：先定位（verdict），再教学（steps），最后挂知识点与相似题。

三次外部调用里只有前两次问模型：知识点从词表里选（随 verdict 一起返回），
相似题从受控题库里检索。这样「标签体系」和「题目来源」都不在模型手里，
幻觉没有发挥空间。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import prompts
from ..client import LLMClient
from ..rag import expand_codes, load_bank, load_vocab, prompt_lines
from ..rag.retriever import QuestionBank
from ..schema import (
    normalize_knowledge_points,
    normalize_steps,
    normalize_verdict,
)

_SUBJECT_LABELS = {
    "math": "数学（高数 / 线代 / 概率论）",
    "physics": "大学物理",
    "chemistry": "化学",
    "other": "其他",
}


@dataclass(frozen=True)
class Diagnosis:
    """AI 侧的诊断结果，字段与契约 §2 一一对应，由后端映射成响应模型。"""

    verdict: dict[str, Any]
    steps: list[dict[str, Any]]
    knowledge_points: list[dict[str, Any]]
    similar_questions: list[dict[str, Any]]
    model: str
    prompt_version: str
    rag_hit_count: int = 0
    usage: dict[str, Any] = field(default_factory=dict)


def run(
    *,
    question: str,
    answer: str,
    client: LLMClient,
    subject: str = "math",
    similar_count: int = 3,
    need_similar: bool = True,
    vocab: dict[str, dict[str, Any]] | None = None,
    bank: QuestionBank | None = None,
) -> Diagnosis:
    vocab = vocab if vocab is not None else load_vocab()
    target_bank = None
    if need_similar:
        # 题库是本地文件，坏了就是确定性失败；先加载再调模型，避免白花两次调用。
        target_bank = bank if bank is not None else load_bank()

    verdict_raw = client.complete_json(
        system=prompts.system("verdict"),
        user=prompts.user(
            "verdict",
            question=question,
            answer=answer,
            subject=_SUBJECT_LABELS.get(subject, subject),
            vocab=prompt_lines(vocab),
        ),
        # 默认已禁用思考链（见 client 的 thinking_disabled），2000 留足 JSON 余量。
        max_tokens=2000,
    )
    verdict = normalize_verdict(verdict_raw)

    steps: list[dict[str, Any]] = []
    if not verdict["is_correct"]:
        steps_raw = client.complete_json(
            system=prompts.system("steps"),
            user=prompts.user(
                "steps",
                question=question,
                answer=answer,
                error_step_no=verdict["error_step_no"],
                error_type=verdict["error_type"],
                summary=verdict["summary"],
            ),
            max_tokens=2000,
        )
        steps = normalize_steps(steps_raw.get("steps"), error_step_no=verdict["error_step_no"])

    points = normalize_knowledge_points(verdict_raw.get("knowledge_points"), vocab)

    similar: list[dict[str, Any]] = []
    if need_similar:
        similar = target_bank.search(
            knowledge_points=expand_codes(
                [point["code"] for point in points], vocab
            ),
            exclude_text=question,
            k=similar_count,
        )

    return Diagnosis(
        verdict=verdict,
        steps=steps,
        knowledge_points=points,
        similar_questions=similar,
        model=getattr(client, "model", ""),
        prompt_version=prompts.PROMPT_VERSION,
        rag_hit_count=len(similar),
        usage=dict(getattr(client, "last_usage", {}) or {}),
    )