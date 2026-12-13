"""Daily 3 Questions skill discovery tests."""

from typer.testing import CliRunner

from soloflow.cli.main import app
from soloflow.core.skill_discovery import (
    DISCOVERY_QUESTIONS,
    DiscoveryAnswers,
    build_discovered_skill,
    suggest_template_key,
)
from soloflow.core.skill_loader import load_skill, validate_skill

runner = CliRunner()


def test_discovery_questions_are_three_and_crisp():
    assert len(DISCOVERY_QUESTIONS) == 3
    assert all(isinstance(q, str) and q.strip() for q in DISCOVERY_QUESTIONS)


def test_build_discovered_skill_passes_validation():
    answers = DiscoveryAnswers(
        repetitive_task="写每日运营文章",
        io_spec="输入要点，输出 Markdown 初稿",
        pitfalls="不要啰嗦；必须带行动号召",
        skill_name="daily-content-writer",
    )

    skill = build_discovered_skill(answers)

    assert skill.meta.name == "daily-content-writer"
    assert validate_skill(skill) == []
    assert skill.rules
    assert "不要啰嗦" in skill.rules
    assert skill.body.strip()


def test_build_discovered_skill_kebab_cases_names():
    answers = DiscoveryAnswers(
        repetitive_task="写文章",
        io_spec="markdown",
        pitfalls="避免重复",
        skill_name="My Task 123",
    )

    skill = build_discovered_skill(answers)

    assert skill.meta.name == "my-task-123"


def test_suggest_template_key_is_deterministic():
    assert (
        suggest_template_key(
            DiscoveryAnswers(repetitive_task="写文章", io_spec="markdown", pitfalls="")
        )
        == "writer"
    )
    assert (
        suggest_template_key(
            DiscoveryAnswers(repetitive_task="代码审查", io_spec="diff", pitfalls="")
        )
        == "reviewer"
    )
    assert (
        suggest_template_key(
            DiscoveryAnswers(repetitive_task="市场调研", io_spec="报告", pitfalls="")
        )
        == "researcher"
    )


def test_discover_cli_saves_non_interactively(tmp_path):
    result = runner.invoke(
        app,
        [
            "playbook",
            "discover",
            "--task",
            "写文章",
            "--io",
            "输入要点，输出 Markdown",
            "--pitfalls",
            "不要啰嗦",
            "--name",
            "my-daily-task",
            "--output-dir",
            str(tmp_path),
            "--save",
        ],
    )

    assert result.exit_code == 0, result.output
    skill_path = tmp_path / "my-daily-task" / "PLAYBOOK.md"
    assert skill_path.exists()

    skill = load_skill(skill_path)
    assert skill.meta.name == "my-daily-task"
    assert "不要啰嗦" in skill.rules


def test_discover_cli_no_save_previews(tmp_path):
    result = runner.invoke(
        app,
        [
            "playbook",
            "discover",
            "--task",
            "写文章",
            "--io",
            "markdown",
            "--pitfalls",
            "避免重复",
            "--output-dir",
            str(tmp_path),
            "--no-save",
        ],
    )

    assert result.exit_code == 0, result.output
    assert not (tmp_path / "writer-task" / "PLAYBOOK.md").exists()
