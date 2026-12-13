"""Skill self-healing loop tests."""

from unittest.mock import patch

import httpx

from soloflow.core.skill_healing import (
    build_healing_rule,
    heal_skill_after_retry,
)
from soloflow.core.skill_loader import load_skill, save_playbook
from soloflow.llm.client import LLMResult, chat
from soloflow.models.skill import SkillFile, SkillMeta


def _skill(rules=None, extra_frontmatter=None):
    return SkillFile(
        meta=SkillMeta(name="heal-test", description="自愈测试"),
        rules=list(rules or []),
        body="## Instructions\n\n测试正文。",
        extra_frontmatter=extra_frontmatter or {},
    )


def _mock_client(handler):
    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def create_client(**kwargs):
        return real_client(transport=transport, **kwargs)

    return patch("soloflow.llm.client.httpx.Client", side_effect=create_client)


def test_llm_result_attempts_increment_on_retry_success():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] < 2:
            return httpx.Response(429, request=request)
        return httpx.Response(
            200,
            json={
                "id": "req-retry",
                "model": "deepseek-v4-flash",
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
            request=request,
        )

    with (
        patch("soloflow.llm.client._get_api_key", return_value="sk-test"),
        _mock_client(handler),
        patch("soloflow.llm.client.time.sleep"),
    ):
        result = chat([{"role": "user", "content": "test"}], max_retries=2)

    assert result.attempts == 2
    assert result.retry_errors == ["HTTP 429 (rate limit)"]


def test_heal_skill_is_default_off():
    skill = _skill(rules=["规则1"], extra_frontmatter={"custom": "keep-me"})
    result = LLMResult(content="ok", attempts=2, retry_errors=["HTTP 429 (rate limit)"])

    record = heal_skill_after_retry(skill, None, result)

    assert record is None
    assert skill.rules == ["规则1"]


def test_heal_skill_dry_run_skips_write(tmp_path):
    skill = _skill()
    path = tmp_path / "heal"
    result = LLMResult(content="ok", attempts=2, retry_errors=["HTTP 429 (rate limit)"])

    record = heal_skill_after_retry(skill, path, result, enabled=True, dry_run=True)

    assert record is None
    assert skill.rules == []
    assert not (path / "PLAYBOOK.md").exists()


def test_heal_skill_appends_and_preserves_extra_frontmatter(tmp_path):
    skill = _skill(rules=["规则1"], extra_frontmatter={"custom_meta": {"a": 1}})
    path = tmp_path / "heal"
    save_playbook(skill, path)

    result = LLMResult(content="ok", attempts=2, retry_errors=["HTTP 429 (rate limit)"])
    record = heal_skill_after_retry(skill, path, result, enabled=True)

    assert record is not None
    assert record.attempts == 2
    assert record.rule_added.startswith("[自愈]")
    assert record.skill_path.endswith("PLAYBOOK.md")

    loaded = load_skill(path)
    assert loaded.extra_frontmatter == {"custom_meta": {"a": 1}}
    assert record.rule_added in loaded.rules


def test_heal_skill_deduplicates_rules(tmp_path):
    skill = _skill()
    path = tmp_path / "heal"
    save_playbook(skill, path)
    result = LLMResult(content="ok", attempts=2, retry_errors=["HTTP 429 (rate limit)"])

    first = heal_skill_after_retry(skill, path, result, enabled=True)
    assert first is not None
    rule_count = len(skill.rules)

    second = heal_skill_after_retry(skill, path, result, enabled=True)
    assert second is None
    assert len(skill.rules) == rule_count


def test_heal_skill_respects_rule_cap(tmp_path):
    skill = _skill(rules=[f"[自愈] existing-{i}" for i in range(10)])
    path = tmp_path / "heal"
    save_playbook(skill, path)

    result = LLMResult(content="ok", attempts=2, retry_errors=["HTTP 500 (server error)"])
    record = heal_skill_after_retry(skill, path, result, enabled=True)

    assert record is None
    loaded = load_skill(path)
    healing_rules = [r for r in loaded.rules if r.startswith("[自愈]")]
    assert len(healing_rules) == 10


def test_build_healing_rule_is_deterministic_and_sanitized():
    rule_a = build_healing_rule(["HTTP 429 (rate limit)", "请求超时 (timeout)"], 2)
    rule_b = build_healing_rule(["请求超时 (timeout)", "HTTP 429 (rate limit)"], 2)

    assert rule_a == rule_b
    assert "HTTP 429" in rule_a
    assert "请求超时" in rule_a
    assert "Bearer" not in rule_a
