"""Product boundary. Replace the contract, examples and checks with the agreed PRD."""

import json

from pydantic import BaseModel, ConfigDict, Field


class Inputs(BaseModel):
    """Public form fields. Supported controls: text, textarea, URL, number, enum."""

    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )
    text: str = Field(
        title="任务内容",
        description="输入任务及所需材料",
        min_length=1,
        max_length=2000,
        json_schema_extra={"control": "textarea"},
    )


def encode(inputs):
    data = Inputs.model_validate(inputs).model_dump(mode="json")
    if list(data) == ["text"] and isinstance(data["text"], str):
        return data["text"]
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    result: str = Field(min_length=1, max_length=1200)
    basis: str = Field(min_length=1, max_length=600)


PROMPT = "根据用户提供的材料完成任务。只返回 JSON，result 为处理结果，basis 为可核对的材料依据或缺失信息。不得虚构事实或执行外部操作。"
PROBE_INPUTS = {"text": "从下列通知中提取截止时间。项目资料请在周三下午三点前提交。"}
DEMO = {
    "result": "本次输入已保存。",
    "basis": "本地演示未调用模型。配置模型后可验证业务输出。",
}


def validate(plan):
    if plan.result == plan.basis:
        raise ValueError("结果和依据不应完全相同")


def review_hint(plan):
    return ""
