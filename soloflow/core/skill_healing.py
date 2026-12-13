"""Skill self-healing loop.

When a retryable LLM failure succeeds on retry, this module can append a
concise, secret-free guardrail rule back into the skill file so the same
transient failure is avoided on the next run.

This module is intentionally pure core: it imports nothing from ``soloflow.cli``.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from soloflow.core.skill_loader import save_playbook
from soloflow.llm.client import LLMResult
from soloflow.models.skill import SkillFile

# Healing rules are capped so a frequently-retried skill never grows without bound.
MAX_HEALING_RULES = 10
_HEALING_RULE_PREFIX = "[自愈]"


@dataclass
class HealingRecord:
    """A record of one successful self-healing write-back."""

    timestamp: str
    attempts: int
    error_summary: str
    rule_added: str
    skill_path: str


def build_healing_rule(error_summaries: list[str], attempts: int) -> str:
    """Deterministically build a concise, actionable guardrail rule.

    The rule never leaks secrets or raw stack traces: only short, sanitized
    error summaries are embedded.
    """
    cleaned: list[str] = []
    for summary in error_summaries:
        text = str(summary).replace("\r", " ").replace("\n", " ").strip()
        if not text:
            continue
        cleaned.append(text[:120])

    if not cleaned:
        cleaned = ["可重试的临时错误"]

    # Sort for determinism regardless of input ordering.
    unique = sorted(set(cleaned))
    joined = "；".join(unique)
    return (
        f"{_HEALING_RULE_PREFIX} 遇到可重试故障（{joined}）时，"
        f"已自动重试 {attempts} 次后成功；下次执行前请优先规避该触发条件，"
        "并保持输出格式稳定。"
    )


def heal_skill_after_retry(
    skill: SkillFile,
    skill_path: Path,
    llm_result: LLMResult,
    *,
    enabled: bool = False,
    dry_run: bool = False,
) -> HealingRecord | None:
    """Optionally append a healing guardrail rule to ``skill.rules``.

    This is opt-in and read-only unless ``enabled=True``. A rule is only
    written when the result actually retried at least once, is not already
    present, and the healing-rule cap has not been reached.
    """
    if not enabled or dry_run or llm_result.attempts <= 1:
        return None

    rule = build_healing_rule(llm_result.retry_errors, llm_result.attempts)
    existing_healing_rules = [r for r in skill.rules if r.startswith(_HEALING_RULE_PREFIX)]
    if rule in skill.rules or len(existing_healing_rules) >= MAX_HEALING_RULES:
        return None

    skill.rules.append(rule)
    saved_path = save_playbook(skill, skill_path)

    return HealingRecord(
        timestamp=datetime.now(UTC).isoformat(),
        attempts=llm_result.attempts,
        error_summary="；".join(llm_result.retry_errors) or "可重试的临时错误",
        rule_added=rule,
        skill_path=str(saved_path),
    )
