"""接口数据结构，与 docs/api-contract.md 逐字段对应。

改这里之前先改契约——契约是三方共用的唯一口径。
"""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ErrorType(str, Enum):
    """五类错因，唯一权威定义见契约 §2。"""

    concept_confusion = "concept_confusion"
    formula_misuse = "formula_misuse"
    logic_gap = "logic_gap"
    calculation_slip = "calculation_slip"
    misreading = "misreading"


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=2000, description="题面原文")
    subject: Literal["math", "physics", "chemistry", "other"] = "other"
    source: str = Field(default="user_input", max_length=64)


class StudentAnswer(BaseModel):
    text: str = Field(
        min_length=1, max_length=3000, description="学生的完整解题过程，不只是最终答案"
    )
    final_answer: str | None = Field(default=None, max_length=500)


class DiagnoseOptions(BaseModel):
    need_similar_questions: bool = True
    similar_count: int = Field(default=3, ge=1, le=5)


class DiagnoseRequest(BaseModel):
    request_id: str = Field(min_length=8, max_length=64, description="UUID v4，用于幂等与追踪")
    question: Question
    student_answer: StudentAnswer
    options: DiagnoseOptions = Field(default_factory=DiagnoseOptions)

    @field_validator("request_id")
    @classmethod
    def _no_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("request_id 不能为空")
        return v.strip()


class Verdict(BaseModel):
    is_correct: bool
    error_step_no: int | None = None
    error_type: ErrorType | None = None
    secondary_types: list[ErrorType] = Field(default_factory=list)
    summary: str


class Step(BaseModel):
    step_no: int = Field(ge=1)
    student_step: str
    correct_step: str
    status: Literal["ok", "error", "uncertain"] = "ok"
    difference: str | None = None
    comment: str | None = None


class KnowledgePoint(BaseModel):
    code: str
    name: str
    confidence: float = Field(ge=0, le=1)
    role: Literal["primary", "secondary"] = "secondary"


class SimilarQuestion(BaseModel):
    text: str
    knowledge_point: str
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    answer_available: bool = False


class Meta(BaseModel):
    model: str
    latency_ms: int
    rag_hit_count: int = 0
    prompt_version: str
    created_at: str
    fake_mode: bool = False


class DiagnoseResponse(BaseModel):
    request_id: str
    diagnosis_id: str
    verdict: Verdict
    steps: list[Step]
    knowledge_points: list[KnowledgePoint]
    similar_questions: list[SimilarQuestion]
    meta: Meta
