"""Lightweight "Daily 3 Questions" skill discovery.

Turns three short answers about repetitive daily work into a validated
Playbook/Skill draft. This module is pure core and has no TTY or CLI imports,
so it can be tested directly.
"""

import re
from dataclasses import dataclass

from soloflow.models.skill import CoSTAR, SkillConfig, SkillFile, SkillMeta

DISCOVERY_QUESTIONS = (
    "今天最耗时的重复办公/创作任务是什么？",
    "你通常输入什么素材、希望得到什么格式的输出？",
    "这个任务最容易出错或最需要避免的坑是什么？",
)


@dataclass
class DiscoveryAnswers:
    """Answers collected by the three-question discovery flow."""

    repetitive_task: str
    io_spec: str
    pitfalls: str
    skill_name: str | None = None


_TEMPLATE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "reviewer": (
        "review",
        "审查",
        "评审",
        "检查",
        "code",
        "代码",
        "校对",
    ),
    "researcher": (
        "research",
        "调研",
        "研究",
        "分析",
        "市场",
        "调查",
        "情报",
    ),
    "writer": (
        "write",
        "写作",
        "撰写",
        "文案",
        "文章",
        "内容",
        "创作",
        "编辑",
    ),
}


def suggest_template_key(answers: DiscoveryAnswers) -> str:
    """Deterministically suggest a template key from the task text.

    Ordering is intentional: review/research signals win over generic
    writer signals, so ambiguous answers resolve consistently.
    """
    text = f"{answers.repetitive_task} {answers.io_spec}".lower()
    for key in ("reviewer", "researcher", "writer"):
        if any(keyword in text for keyword in _TEMPLATE_KEYWORDS[key]):
            return key
    return "writer"


def _slugify(text: str, fallback: str) -> str:
    """Convert arbitrary text into a valid kebab-case skill name segment."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    slug = re.sub(r"-+", "-", slug)
    if not slug:
        return fallback
    if slug[0].isdigit():
        slug = f"skill-{slug}"
    return slug


def _split_pitfalls(pitfalls: str) -> list[str]:
    """Split the pitfalls answer into non-empty guardrail rules."""
    parts = re.split(r"[\n;；,，]+", pitfalls or "")
    return [part.strip() for part in parts if part.strip()]


def build_discovered_skill(answers: DiscoveryAnswers) -> SkillFile:
    """Build a valid SkillFile from discovery answers.

    ``validate_skill(skill)`` returns no issues for the generated draft.
    """
    template_key = suggest_template_key(answers)
    task_slug = _slugify(answers.repetitive_task, "task")
    if answers.skill_name and _slugify(answers.skill_name, ""):
        name = _slugify(answers.skill_name, "task")
    else:
        name = f"{template_key}-{task_slug}"

    # Keep the name within the model's 64-character limit.
    name = name[:64].rstrip("-")

    repetitive_task = (answers.repetitive_task or "").strip()
    io_spec = (answers.io_spec or "").strip()
    pitfalls = (answers.pitfalls or "").strip()

    description = (
        f"自动化处理重复任务：{repetitive_task}。"
        f"输入输出规范：{io_spec}。"
        f"需要规避的坑：{pitfalls}。"
    )[:1024]

    rules = _split_pitfalls(pitfalls) or ["保持输出格式稳定"]

    body = (
        "## Instructions\n\n"
        f"1. 确认输入素材：{io_spec or '根据任务上下文判断'}\n"
        f"2. 完成重复任务：{repetitive_task or '按目标执行'}\n"
        f"3. 规避已知坑：{pitfalls or '保持输出稳定'}\n"
        "4. 按约定的输出格式返回结果\n"
    )

    return SkillFile(
        meta=SkillMeta(
            name=name,
            version="0.1.0",
            description=description,
            tags=[template_key, "discovered"],
        ),
        costar=CoSTAR(
            context=(
                "你是一位熟练的自动化助手，专门处理以下重复性工作："
                f"{repetitive_task or '日常重复任务'}。"
            ),
            objective=f"根据输入输出规范完成任务：{io_spec or '遵循用户给定格式'}。",
            style="结构化、可复用、输出稳定",
            tone="专业、简洁",
            audience="日常办公用户",
            response_format=io_spec or "按用户约定的格式输出",
        ),
        config=SkillConfig(),
        rules=rules,
        examples=[],
        tests=[],
        body=body,
    )
