import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from system_intelligence import __version__
from system_intelligence.cli.main import app

runner = CliRunner()


def _init_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=path, check=True)
    (path / "README.md").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=path, check=True)


def test_version_command() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_doctor_command_runs_and_reports_checks() -> None:
    result = runner.invoke(app, ["doctor"])
    assert "python-version" in result.stdout
    assert "git-available" in result.stdout


def test_unimplemented_command_fails_clearly() -> None:
    result = runner.invoke(app, ["design"])
    assert result.exit_code == 1
    assert "not implemented yet" in result.stdout + (result.stderr or "")


def test_inspect_command_reports_summary(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Hi\n", encoding="utf-8")

    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert "Git repository: no" in result.stdout
    assert "Remote: none configured" in result.stdout
    assert "License: unknown" in result.stdout
    assert "Languages: Python" in result.stdout
    assert "Root documents: 1 (README.md)" in result.stdout


def test_inspect_command_reports_discovered_agents(tmp_path: Path) -> None:
    """`si inspect` already lists discovered Skills by name but never even
    listed Agents at all -- a peer Component discovered the same way, with
    its own dedicated `agents = [...]` extraction never wired to any
    output line, so a real `.claude/agents/*.md` Agent was completely
    invisible in this command's summary, even though it fully appears in
    both the static report and the dashboard."""
    agents_dir = tmp_path / ".claude" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "code-reviewer.md").write_text(
        "---\nname: code-reviewer\ndescription: Reviews code for bugs\n---\n",
        encoding="utf-8",
    )

    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert "Agents: 1 (code-reviewer)" in result.stdout


def test_inspect_command_reports_discovered_adrs(tmp_path: Path) -> None:
    """`si inspect` already extracts Skills/Agents/CI jobs/Root documents
    by name, and `discovery/adr.py::detect_adrs` already discovers ADRs
    into `Snapshot.adrs` (fully surfaced in the dashboard's "Architecture
    Decisions" tab) -- but this command never even read `snapshot.adrs`,
    so a real, discovered ADR was completely invisible in this command's
    summary."""
    adr_dir = tmp_path / "docs" / "adr"
    adr_dir.mkdir(parents=True)
    (adr_dir / "ADR-001-use-pydantic.md").write_text(
        "# ADR-001: Use pydantic\n\nStatus: Accepted\n", encoding="utf-8"
    )

    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert "ADRs: 1 (Use pydantic)" in result.stdout


def test_inspect_command_reports_git_repository_yes_with_no_remote(tmp_path: Path) -> None:
    """A real, valid git repository with real commits but no configured
    (or unfetched) `origin` remote must never be reported as "not a git
    repository" just because `default_branch` (which requires a
    resolvable remote symref) happens to be unset -- those are two
    distinct facts."""
    (tmp_path / "README.md").write_text("# Hi\n", encoding="utf-8")
    _init_repo(tmp_path)

    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert "Git repository: yes (no remote branch detected)" in result.stdout
    assert "Remote: none configured" in result.stdout


def test_inspect_command_reports_configured_remote_url(tmp_path: Path) -> None:
    """`Repository.url` (the real `git remote get-url origin`, captured
    with its own dedicated Evidence in discovery/git_metadata.py) was
    genuinely populated by discovery but never printed by any consumer --
    `si inspect` already prints every other GitMetadata-derived fact
    (is_git_repository, default_branch, last_commit_*, license) except
    this one."""
    (tmp_path / "README.md").write_text("# Hi\n", encoding="utf-8")
    _init_repo(tmp_path)
    subprocess.run(
        ["git", "remote", "add", "origin", "https://example.com/octocat/demo.git"],
        cwd=tmp_path,
        check=True,
    )

    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert "Remote: https://example.com/octocat/demo.git" in result.stdout


def test_inspect_command_reports_known_license(tmp_path: Path) -> None:
    (tmp_path / "LICENSE").write_text(
        "MIT License\n\nPermission is hereby granted, free of charge, to any person obtaining "
        "a copy of this software and associated documentation files, to deal in the Software "
        "without restriction.\n",
        encoding="utf-8",
    )

    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert "License: MIT" in result.stdout


def test_inspect_command_reports_last_commit_when_a_git_repository(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Hi\n", encoding="utf-8")
    _init_repo(tmp_path)

    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert "Last commit: " in result.stdout
    assert "uncommitted changes" not in result.stdout


def test_inspect_command_reports_dirty_working_tree(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Hi\n", encoding="utf-8")
    _init_repo(tmp_path)
    (tmp_path / "untracked.txt").write_text("new\n", encoding="utf-8")

    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert "uncommitted changes" in result.stdout


def test_inspect_command_no_git_repository_omits_last_commit_line(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Hi\n", encoding="utf-8")

    result = runner.invoke(app, ["inspect", str(tmp_path)])

    assert result.exit_code == 0
    assert "Last commit:" not in result.stdout


def test_inspect_command_writes_snapshot_with_out(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    out_dir = tmp_path / "out"

    result = runner.invoke(app, ["inspect", str(target_dir), "--out", str(out_dir)])

    assert result.exit_code == 0
    written = list(out_dir.glob("snapshot-*/manifest.json"))
    assert len(written) == 1


def test_inspect_command_missing_target_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["inspect", str(tmp_path / "nope")])
    assert result.exit_code == 1
    assert "does not exist" in result.stdout + (result.stderr or "")


def test_inspect_command_resolves_a_github_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clone_dir = tmp_path / "cloned"
    clone_dir.mkdir()
    (clone_dir / "README.md").write_text("# Hi\n", encoding="utf-8")

    monkeypatch.setattr(
        "system_intelligence.discovery.target.clone_github_repository", lambda _spec: clone_dir
    )

    result = runner.invoke(app, ["inspect", "octocat/Hello-World"])

    assert result.exit_code == 0
    assert "Target: octocat/Hello-World" not in result.stdout  # locator, not name, is printed
    assert str(clone_dir.resolve()) in result.stdout


def test_inspect_command_github_clone_failure_fails_clearly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from system_intelligence.discovery.github_target import GitHubTargetError

    def _fail(_spec: str) -> None:
        raise GitHubTargetError("failed to clone 'no/such-repo': repository not found")

    monkeypatch.setattr("system_intelligence.discovery.target.clone_github_repository", _fail)

    result = runner.invoke(app, ["inspect", "no/such-repo"])

    assert result.exit_code == 1
    assert "repository not found" in result.stdout + (result.stderr or "")


def test_diagnose_command_reports_findings(tmp_path: Path) -> None:
    # An empty directory: no README/LICENSE/CONTRIBUTING, no CI, no tests.
    result = runner.invoke(app, ["diagnose", str(tmp_path)])

    assert result.exit_code == 0
    assert "documentation_gap" not in result.stdout  # category isn't printed, statement is
    assert "No README file was found" in result.stdout
    assert "No CI configuration" in result.stdout
    assert "HIGH (" in result.stdout or "MEDIUM (" in result.stdout


def test_diagnose_command_missing_target_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["diagnose", str(tmp_path / "nope")])
    assert result.exit_code == 1
    assert "does not exist" in result.stdout + (result.stderr or "")


def test_diagnose_command_writes_snapshot_with_out(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    out_dir = tmp_path / "out"

    result = runner.invoke(app, ["diagnose", str(target_dir), "--out", str(out_dir)])

    assert result.exit_code == 0
    written = list(out_dir.glob("snapshot-*/findings.json"))
    assert len(written) == 1


def test_report_command_writes_html_and_snapshot(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "README.md").write_text("# Hi\n", encoding="utf-8")
    out_dir = tmp_path / "out"

    result = runner.invoke(app, ["report", str(target_dir), "--out", str(out_dir)])

    assert result.exit_code == 0
    report_html = (out_dir / "report.html").read_text(encoding="utf-8")
    assert "<html" in report_html
    assert "System Intelligence report" in report_html
    assert len(list(out_dir.glob("snapshot-*/manifest.json"))) == 1


def test_report_command_missing_target_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["report", str(tmp_path / "nope")])
    assert result.exit_code == 1
    assert "does not exist" in result.stdout + (result.stderr or "")


def test_schema_command_writes_one_file_per_canonical_snapshot_file(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"

    result = runner.invoke(app, ["schema", "--out", str(out_dir)])

    assert result.exit_code == 0
    assert (out_dir / "components.schema.json").exists()
    assert (out_dir / "manifest.schema.json").exists()
    assert (out_dir / "dashboard_data.schema.json").exists()
    schema = json.loads((out_dir / "capabilities.schema.json").read_text(encoding="utf-8"))
    assert schema["type"] == "array"


def test_diff_command_reports_added_and_resolved(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()

    before_out = tmp_path / "before"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(before_out)])
    before_dir = next(before_out.glob("snapshot-*"))

    (target_dir / "README.md").write_text("# Hi\n", encoding="utf-8")
    after_out = tmp_path / "after"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(after_out)])
    after_dir = next(after_out.glob("snapshot-*"))

    result = runner.invoke(app, ["diff", str(before_dir), str(after_dir)])

    assert result.exit_code == 0
    assert "Components added" in result.stdout
    assert "document:README.md" in result.stdout
    assert "Findings resolved" in result.stdout


def test_diff_command_no_changes(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    out_dir = tmp_path / "out"

    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(out_dir)])
    snapshot_dir = next(out_dir.glob("snapshot-*"))

    result = runner.invoke(app, ["diff", str(snapshot_dir), str(snapshot_dir)])

    assert result.exit_code == 0
    assert "No changes detected." in result.stdout


def test_diff_command_missing_manifest_fails_clearly(tmp_path: Path) -> None:
    empty_a = tmp_path / "a"
    empty_b = tmp_path / "b"
    empty_a.mkdir()
    empty_b.mkdir()

    result = runner.invoke(app, ["diff", str(empty_a), str(empty_b)])

    assert result.exit_code == 1
    assert "no manifest.json" in result.stdout + (result.stderr or "")


def test_watch_command_first_run_records_baseline(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    state_dir = tmp_path / "watch-state"

    result = runner.invoke(app, ["watch", str(target_dir), "--state-dir", str(state_dir)])

    assert result.exit_code == 0
    assert "recording this scan as the baseline" in result.stdout
    assert (state_dir / "latest.txt").is_file()
    recorded_id = (state_dir / "latest.txt").read_text(encoding="utf-8").strip()
    assert (state_dir / recorded_id / "manifest.json").is_file()


def test_watch_command_second_run_reports_no_drift_when_unchanged(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    state_dir = tmp_path / "watch-state"

    runner.invoke(app, ["watch", str(target_dir), "--state-dir", str(state_dir)])
    result = runner.invoke(app, ["watch", str(target_dir), "--state-dir", str(state_dir)])

    assert result.exit_code == 0
    assert "Baseline:" in result.stdout
    assert "Current:" in result.stdout
    assert "No drift detected since the last watch run." in result.stdout


def test_watch_command_detects_new_finding_as_drift(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "README.md").write_text("# Hi\n", encoding="utf-8")
    state_dir = tmp_path / "watch-state"

    runner.invoke(app, ["watch", str(target_dir), "--state-dir", str(state_dir)])
    (target_dir / "README.md").unlink()
    result = runner.invoke(app, ["watch", str(target_dir), "--state-dir", str(state_dir)])

    assert result.exit_code == 0
    assert "Findings introduced" in result.stdout


def test_watch_command_keeps_each_run_as_its_own_immutable_snapshot(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    state_dir = tmp_path / "watch-state"

    runner.invoke(app, ["watch", str(target_dir), "--state-dir", str(state_dir)])
    first_id = (state_dir / "latest.txt").read_text(encoding="utf-8").strip()
    runner.invoke(app, ["watch", str(target_dir), "--state-dir", str(state_dir)])
    second_id = (state_dir / "latest.txt").read_text(encoding="utf-8").strip()

    assert first_id != second_id
    # Neither run's own snapshot directory is deleted by a later run.
    assert (state_dir / first_id / "manifest.json").is_file()
    assert (state_dir / second_id / "manifest.json").is_file()


def test_watch_command_out_option_also_writes_snapshot(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    state_dir = tmp_path / "watch-state"
    out_dir = tmp_path / "out"

    result = runner.invoke(
        app,
        ["watch", str(target_dir), "--state-dir", str(state_dir), "--out", str(out_dir)],
    )

    assert result.exit_code == 0
    assert next(out_dir.glob("snapshot-*")).joinpath("manifest.json").is_file()


def test_watch_command_missing_target_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["watch", str(tmp_path / "nope")])

    assert result.exit_code == 1
    assert "does not exist" in result.stdout + (result.stderr or "")


def test_research_command_reports_ranked_candidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = {
        "items": [
            {
                "full_name": "psf/black",
                "html_url": "https://github.com/psf/black",
                "license": {"spdx_id": "MIT"},
                "pushed_at": "2026-08-01T00:00:00Z",
                "stargazers_count": 12345,
                "archived": False,
            }
        ]
    }

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(response).encode()

    monkeypatch.setattr("system_intelligence.research.github._default_http_get", _fake_http_get)

    result = runner.invoke(
        app, ["research", "black formatter", "--cache-dir", str(tmp_path / "cache")]
    )

    assert result.exit_code == 0
    assert "psf/black" in result.stdout
    assert "MIT" in result.stdout
    assert "functional_fit" in result.stdout


def test_research_command_mcp_registry_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = {
        "servers": [
            {
                "server": {
                    "name": "com.pulsemcp/remote-filesystem",
                    "description": "MCP server for remote filesystem operations.",
                    "version": "0.1.2",
                    "repository": {
                        "url": "https://github.com/pulsemcp/mcp-servers",
                        "source": "github",
                    },
                }
            }
        ]
    }

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(response).encode()

    monkeypatch.setattr(
        "system_intelligence.research.mcp_registry._default_http_get", _fake_http_get
    )

    result = runner.invoke(
        app,
        [
            "research",
            "filesystem",
            "--provider",
            "mcp-registry",
            "--cache-dir",
            str(tmp_path / "cache"),
        ],
    )

    assert result.exit_code == 0
    assert "com.pulsemcp/remote-filesystem" in result.stdout
    assert "license: unknown (unknown)" in result.stdout
    # The MCP registry's own schema has no "archived" field at all -- this
    # must never be displayed as the fabricated claim "not archived".
    assert "archived: unknown" in result.stdout
    assert "not archived" not in result.stdout


def test_research_command_unknown_provider_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        ["research", "x", "--provider", "bogus", "--cache-dir", str(tmp_path / "cache")],
    )

    assert result.exit_code == 1
    assert "unknown --provider" in (result.stdout + (result.stderr or ""))


def test_research_command_uses_cache_on_second_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call_count = 0

    response = {"items": [{"full_name": "psf/black", "html_url": "https://github.com/psf/black"}]}

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        nonlocal call_count
        call_count += 1
        return 200, json.dumps(response).encode()

    monkeypatch.setattr("system_intelligence.research.github._default_http_get", _fake_http_get)
    cache_dir = tmp_path / "cache"

    runner.invoke(app, ["research", "q", "--cache-dir", str(cache_dir)])
    result = runner.invoke(app, ["research", "q", "--cache-dir", str(cache_dir)])

    assert call_count == 1
    assert "(cached)" in result.stdout


def test_research_command_cache_does_not_ignore_different_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cache entry written for `--limit 10` must not be silently reused
    for a later `--limit 30` within the same TTL -- previously the cache
    key ignored `limit` entirely, so the second, differently-limited call
    never re-hit the provider and got back the first call's smaller
    result set with no indication the requested limit wasn't honored."""
    call_count = 0

    response = {
        "items": [
            {"full_name": f"org/repo-{i}", "html_url": f"https://github.com/org/repo-{i}"}
            for i in range(2)
        ]
    }

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        nonlocal call_count
        call_count += 1
        return 200, json.dumps(response).encode()

    monkeypatch.setattr("system_intelligence.research.github._default_http_get", _fake_http_get)
    cache_dir = tmp_path / "cache"

    runner.invoke(app, ["research", "q", "--limit", "10", "--cache-dir", str(cache_dir)])
    result = runner.invoke(app, ["research", "q", "--limit", "30", "--cache-dir", str(cache_dir)])

    assert call_count == 2
    assert "(cached)" not in result.stdout


def test_research_command_network_error_fails_clearly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _raise(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        raise OSError("no network")

    monkeypatch.setattr("system_intelligence.research.github._default_http_get", _raise)

    result = runner.invoke(app, ["research", "q", "--cache-dir", str(tmp_path / "cache")])

    assert result.exit_code == 1
    assert "error" in result.stdout + (result.stderr or "")


def test_improve_command_reports_recommendations(tmp_path: Path) -> None:
    result = runner.invoke(app, ["improve", str(tmp_path)])

    assert result.exit_code == 0
    assert "recommendation(s)" in result.stdout
    assert "No README file was found" in result.stdout


def test_improve_command_reports_expected_benefit(tmp_path: Path) -> None:
    """`Recommendation.expected_benefit` is a first-class, design-mandated
    part of the Recommendation contract (docs/design/docs/04-domain-
    model.md), populated by every recommendation-producing code path --
    but this command's own echo loop never printed it, alongside
    effort/risk/confidence which it already does."""
    result = runner.invoke(app, ["improve", str(tmp_path)])

    assert result.exit_code == 0
    assert "expected benefit: Resolves a high-severity documentation_gap finding." in result.stdout


def test_improve_command_reports_required_approval_level(tmp_path: Path) -> None:
    """`Recommendation.required_approval_level` is a first-class, design-
    mandated part of the Recommendation contract (docs/design/docs/04-
    domain-model.md's "approval requirement"), populated by every
    recommendation-producing code path -- but this command's own echo
    loop never printed it, the same sibling-field gap the
    `expected_benefit` fix immediately above just closed."""
    result = runner.invoke(app, ["improve", str(tmp_path)])

    assert result.exit_code == 0
    assert "required approval: RECOMMEND" in result.stdout


def test_improve_command_healthy_project_has_no_recommendations(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Hi\n", encoding="utf-8")
    (tmp_path / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (tmp_path / "CONTRIBUTING.md").write_text("Contribute\n", encoding="utf-8")
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text("name: CI\n", encoding="utf-8")
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_x.py").write_text("", encoding="utf-8")

    result = runner.invoke(app, ["improve", str(tmp_path)])

    assert result.exit_code == 0
    assert "No recommendations" in result.stdout


def test_improve_command_missing_target_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["improve", str(tmp_path / "nope")])
    assert result.exit_code == 1
    assert "does not exist" in result.stdout + (result.stderr or "")


def test_propose_command_without_research_is_creation(tmp_path: Path) -> None:
    out_path = tmp_path / "proposal.json"

    result = runner.invoke(
        app,
        [
            "propose",
            "Need a markdown renderer",
            "--requirement",
            "renders CommonMark",
            "--out",
            str(out_path),
        ],
    )

    assert result.exit_code == 0
    assert "Proposal kind: creation" in result.stdout
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert written["kind"] == "creation"
    assert written["requirements"] == ["renders CommonMark"]


def test_propose_command_handoff_out_writes_packet(tmp_path: Path) -> None:
    handoff_path = tmp_path / "handoff.json"

    result = runner.invoke(
        app,
        [
            "propose",
            "Need a markdown renderer",
            "--target",
            "/repo/root",
            "--handoff-out",
            str(handoff_path),
        ],
    )

    assert result.exit_code == 0
    assert f"Handoff packet written to {handoff_path}" in result.stdout
    packet = json.loads(handoff_path.read_text(encoding="utf-8"))
    assert packet["target_root"] == "/repo/root"
    assert packet["proposal"]["kind"] == "creation"
    assert "change_plan_file_schema" in packet


def test_propose_command_handoff_out_without_target_fails_clearly() -> None:
    result = runner.invoke(app, ["propose", "Need X", "--handoff-out", "handoff.json"])

    assert result.exit_code == 1
    assert "--handoff-out requires --target" in result.stdout + (result.stderr or "")


def test_propose_command_target_kind_shapes_test_strategy(tmp_path: Path) -> None:
    out_path = tmp_path / "proposal.json"

    result = runner.invoke(
        app,
        ["propose", "Need a linter Skill", "--target-kind", "skill", "--out", str(out_path)],
    )

    assert result.exit_code == 0
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert "SKILL.md" in written["test_strategy"]
    assert len(written["interfaces"]) == 1
    assert "SKILL.md" in written["interfaces"][0]


def test_propose_command_prints_capabilities_interfaces_and_strategies(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "propose",
            "Need a linter Skill",
            "--requirement",
            "lints Python",
            "--target-kind",
            "skill",
        ],
    )

    assert result.exit_code == 0
    assert "Capabilities: lints Python" in result.stdout
    assert "Interfaces: " in result.stdout and "SKILL.md" in result.stdout
    assert "Implementation stages: " in result.stdout
    assert "Test strategy: " in result.stdout
    assert "Security considerations: " in result.stdout
    assert "Documentation requirements: " in result.stdout
    assert "Rollback strategy: " in result.stdout


def test_propose_command_prints_interface_fields_for_skill(tmp_path: Path) -> None:
    """`Interfaces` only ever names the SKILL.md convention as a whole --
    `Interface fields` is the field-level breakdown, grounded in exactly
    what discovery/skills.py parses out of SKILL.md frontmatter, including
    which fields are required vs optional."""
    result = runner.invoke(
        app,
        [
            "propose",
            "Need a linter Skill",
            "--requirement",
            "lints Python",
            "--target-kind",
            "skill",
        ],
    )

    assert result.exit_code == 0
    assert "Interface fields:" in result.stdout
    assert "- name (required):" in result.stdout
    assert "- allowed-tools (optional):" in result.stdout


def test_propose_command_unknown_target_kind_fails_clearly() -> None:
    result = runner.invoke(app, ["propose", "Need X", "--target-kind", "spaceship"])

    assert result.exit_code == 1
    assert "unknown --target-kind" in result.stdout + (result.stderr or "")


def test_propose_command_with_research_query(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = {
        "items": [
            {
                "full_name": "psf/black",
                "html_url": "https://github.com/psf/black",
                "license": {"spdx_id": "MIT"},
                "pushed_at": "2026-08-01T00:00:00Z",
                "archived": False,
            },
            {
                "full_name": "other/formatter",
                "html_url": "https://github.com/other/formatter",
                "license": None,
                "archived": True,
            },
        ]
    }

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(response).encode()

    monkeypatch.setattr("system_intelligence.research.github._default_http_get", _fake_http_get)

    result = runner.invoke(app, ["propose", "Need a formatter", "--research-query", "black"])

    assert result.exit_code == 0
    assert "Proposal kind: integration" in result.stdout
    assert "psf/black" in result.stdout
    assert "Alternatives considered: other/formatter" in result.stdout


def test_propose_command_with_research_query_prints_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`propose_solution` sets `Proposal.dependencies=[best.result.identifier]`
    for every adoption/integration proposal (`proposals/engine.py`), but
    this command's field-by-field echo walked almost every other Proposal
    field in model-declaration order and skipped exactly `dependencies`,
    which sits between `interface_fields` and `implementation_stages` on
    the model -- both of which this command already prints correctly."""
    response = {
        "items": [
            {
                "full_name": "psf/black",
                "html_url": "https://github.com/psf/black",
                "license": {"spdx_id": "MIT"},
                "pushed_at": "2026-08-01T00:00:00Z",
                "archived": False,
            }
        ]
    }

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(response).encode()

    monkeypatch.setattr("system_intelligence.research.github._default_http_get", _fake_http_get)

    result = runner.invoke(app, ["propose", "Need a formatter", "--research-query", "black"])

    assert result.exit_code == 0
    assert "Dependencies: psf/black" in result.stdout


def test_propose_command_research_error_fails_clearly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _raise(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        raise OSError("no network")

    monkeypatch.setattr("system_intelligence.research.github._default_http_get", _raise)

    result = runner.invoke(app, ["propose", "Need X", "--research-query", "x"])

    assert result.exit_code == 1
    assert "error" in result.stdout + (result.stderr or "")


def test_plan_command_with_known_intent_name() -> None:
    result = runner.invoke(app, ["plan", "documentation_only"])

    assert result.exit_code == 0
    assert "Classified" not in result.stdout  # it's already a known intent
    assert "documentation_audit" in result.stdout
    assert "structure_scan" not in result.stdout


def test_plan_command_classifies_free_text() -> None:
    result = runner.invoke(app, ["plan", "Diagnose this repository."])

    assert result.exit_code == 0
    assert "Classified 'Diagnose this repository.' as intent 'diagnose'" in result.stdout
    assert "circular_dependency_detection" in result.stdout


def test_plan_command_list_intents() -> None:
    result = runner.invoke(app, ["plan", "--list"])

    assert result.exit_code == 0
    assert "diagnose" in result.stdout
    assert "documentation_only" in result.stdout


def test_plan_command_requires_request_without_list() -> None:
    result = runner.invoke(app, ["plan"])

    assert result.exit_code == 1
    assert "required" in result.stdout + (result.stderr or "")


def _write_plan_file(path: Path, **overrides: object) -> Path:
    plan = {
        "branch_name": "si/add-license",
        "commit_message": "Add LICENSE",
        "files": {"LICENSE": "MIT\n"},
    }
    plan.update(overrides)
    plan_file = path / "plan.json"
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    return plan_file


def test_execute_command_dry_run_by_default_touches_nothing(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    plan_file = _write_plan_file(tmp_path)

    result = runner.invoke(app, ["execute", str(plan_file), str(tmp_path)])

    assert result.exit_code == 0
    assert "Create local branch 'si/add-license'" in result.stdout
    assert "Dry run only" in result.stdout
    assert not (tmp_path / "LICENSE").exists()


def test_execute_command_denied_without_approval_file(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    plan_file = _write_plan_file(tmp_path)

    result = runner.invoke(app, ["execute", str(plan_file), str(tmp_path), "--approve"])

    assert result.exit_code == 1
    assert "Denied" in result.stdout
    assert not (tmp_path / "LICENSE").exists()


def test_execute_command_applies_with_matching_approval(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    plan_file = _write_plan_file(tmp_path)
    approval_file = tmp_path / "approval.json"
    approval_file.write_text(
        json.dumps(
            {
                "actor": "human:test",
                "scope": "repository",
                "action": "create_local_branch_and_commit",
                "target": str(tmp_path),
                "permission_level": 4,
            }
        ),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "execute",
            str(plan_file),
            str(tmp_path),
            "--approve",
            "--approval-file",
            str(approval_file),
        ],
    )

    assert result.exit_code == 0
    assert "Applied: branch 'si/add-license'" in result.stdout
    assert (tmp_path / "LICENSE").read_text(encoding="utf-8") == "MIT\n"


def _local_approval(
    target: str, action: str = "create_local_branch_and_commit"
) -> dict[str, object]:
    return {
        "actor": "human:test",
        "scope": "repository",
        "action": action,
        "target": target,
        "permission_level": 4,
    }


def test_execute_command_push_requires_repo_option(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    plan_file = _write_plan_file(tmp_path)
    approval_file = tmp_path / "approval.json"
    approval_file.write_text(json.dumps(_local_approval(str(tmp_path))), encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "execute",
            str(plan_file),
            str(tmp_path),
            "--approve",
            "--approval-file",
            str(approval_file),
            "--push",
        ],
    )

    assert result.exit_code == 1
    assert "--repo" in result.stdout + (result.stderr or "")


def test_execute_command_push_requires_github_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    _init_repo(tmp_path)
    plan_file = _write_plan_file(tmp_path)
    approval_file = tmp_path / "approval.json"
    approval_file.write_text(json.dumps(_local_approval(str(tmp_path))), encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "execute",
            str(plan_file),
            str(tmp_path),
            "--approve",
            "--approval-file",
            str(approval_file),
            "--push",
            "--repo",
            "o/r",
        ],
    )

    assert result.exit_code == 1
    assert "GITHUB_TOKEN" in result.stdout + (result.stderr or "")


def test_execute_command_push_denied_without_a_create_draft_pr_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    _init_repo(tmp_path)
    plan_file = _write_plan_file(tmp_path)
    approval_file = tmp_path / "approval.json"
    # Only the local action is approved -- the remote action needs its own.
    approval_file.write_text(json.dumps(_local_approval(str(tmp_path))), encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "execute",
            str(plan_file),
            str(tmp_path),
            "--approve",
            "--approval-file",
            str(approval_file),
            "--push",
            "--repo",
            "o/r",
        ],
    )

    assert result.exit_code == 1
    assert "Draft PR denied" in result.stdout
    # The local step still succeeded and is not rolled back.
    assert (tmp_path / "LICENSE").read_text(encoding="utf-8") == "MIT\n"


def test_execute_command_push_opens_a_draft_pr_with_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    remote = tmp_path / "remote.git"
    remote.mkdir()
    subprocess.run(["git", "init", "-q", "--bare"], cwd=remote, check=True)
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _init_repo(repo_dir)
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=repo_dir, check=True)

    plan_file = _write_plan_file(repo_dir)
    approval_file = tmp_path / "approval.json"
    approval_file.write_text(
        json.dumps(
            [
                _local_approval(str(repo_dir)),
                _local_approval("o/r", action="create_draft_pr"),
            ]
        ),
        encoding="utf-8",
    )

    def _fake_post(url: str, headers: dict[str, str], body: bytes) -> tuple[int, bytes]:
        return 201, json.dumps(
            {"number": 9, "html_url": "https://github.com/o/r/pull/9", "draft": True}
        ).encode()

    monkeypatch.setattr("system_intelligence.execution.github_pr._default_http_post", _fake_post)

    result = runner.invoke(
        app,
        [
            "execute",
            str(plan_file),
            str(repo_dir),
            "--approve",
            "--approval-file",
            str(approval_file),
            "--push",
            "--repo",
            "o/r",
        ],
    )

    assert result.exit_code == 0
    assert "Draft PR opened: https://github.com/o/r/pull/9" in result.stdout
    branches = subprocess.run(
        ["git", "branch"], cwd=remote, capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout
    assert "si/add-license" in branches


def test_execute_command_invalid_plan_file_fails_clearly(tmp_path: Path) -> None:
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps({"branch_name": "x"}), encoding="utf-8")

    result = runner.invoke(app, ["execute", str(plan_file), str(tmp_path)])

    assert result.exit_code == 1
    assert "invalid plan file" in result.stdout + (result.stderr or "")


def test_execute_command_missing_plan_file_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["execute", str(tmp_path / "nope.json"), str(tmp_path)])

    assert result.exit_code == 1
    assert "error" in result.stdout + (result.stderr or "")


def test_verify_command_reports_passing_command(tmp_path: Path) -> None:
    result = runner.invoke(app, ["verify", "python3 -c print(1)", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Result: PASSED" in result.stdout


def test_verify_command_reports_failing_command(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        ["verify", "python3 -c 'import sys; sys.exit(1)'", "--target", str(tmp_path)],
    )

    assert result.exit_code == 1
    assert "Result: FAILED" in result.stdout


def test_verify_command_missing_executable_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["verify", "definitely-not-a-real-executable-xyz", "--target", str(tmp_path)]
    )

    assert result.exit_code == 1
    assert "not available on PATH" in result.stdout + (result.stderr or "")


def test_verify_command_record_appends_to_snapshot(tmp_path: Path) -> None:
    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()

    result = runner.invoke(
        app,
        ["verify", "python3 -c print(1)", "--target", str(tmp_path), "--record", str(snapshot_dir)],
    )

    assert result.exit_code == 0
    recorded = json.loads((snapshot_dir / "verification.json").read_text(encoding="utf-8"))
    assert len(recorded) == 1
    assert recorded[0]["tests_passed"] is True


def test_verify_command_component_option_is_recorded(tmp_path: Path) -> None:
    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()

    result = runner.invoke(
        app,
        [
            "verify",
            "python3 -c print(1)",
            "--target",
            str(tmp_path),
            "--component",
            "skill-ffmpeg",
            "--record",
            str(snapshot_dir),
        ],
    )

    assert result.exit_code == 0
    recorded = json.loads((snapshot_dir / "verification.json").read_text(encoding="utf-8"))
    assert recorded[0]["component_id"] == "skill-ffmpeg"


def test_verify_command_without_component_option_leaves_it_null(tmp_path: Path) -> None:
    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()

    result = runner.invoke(
        app,
        ["verify", "python3 -c print(1)", "--target", str(tmp_path), "--record", str(snapshot_dir)],
    )

    assert result.exit_code == 0
    recorded = json.loads((snapshot_dir / "verification.json").read_text(encoding="utf-8"))
    assert recorded[0]["component_id"] is None


def test_verify_command_before_after_snapshot_detects_regression(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "README.md").write_text("# Hi\n", encoding="utf-8")
    (target_dir / "LICENSE").write_text("MIT\n", encoding="utf-8")

    before_out = tmp_path / "before"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(before_out)])
    before_dir = next(before_out.glob("snapshot-*"))

    (target_dir / "LICENSE").unlink()  # introduces a new "no LICENSE" finding
    after_out = tmp_path / "after"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(after_out)])
    after_dir = next(after_out.glob("snapshot-*"))

    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()
    result = runner.invoke(
        app,
        [
            "verify",
            "python3 -c print(1)",
            "--target",
            str(target_dir),
            "--before-snapshot",
            str(before_dir),
            "--after-snapshot",
            str(after_dir),
            "--record",
            str(snapshot_dir),
        ],
    )

    # The command itself passed, but a regression was introduced -> non-zero exit.
    assert result.exit_code == 1
    assert "Regressions detected" in result.stdout
    assert "LICENSE" in result.stdout
    recorded = json.loads((snapshot_dir / "verification.json").read_text(encoding="utf-8"))
    assert len(recorded[0]["regressions_found"]) == 1
    assert "LICENSE" in recorded[0]["regressions_found"][0]
    assert recorded[0]["before_snapshot_id"] is not None
    assert recorded[0]["after_snapshot_id"] is not None


def test_verify_command_before_after_snapshot_no_regression_passes(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()

    snap_out = tmp_path / "snap-src"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(snap_out)])
    snap_dir = next(snap_out.glob("snapshot-*"))

    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()
    result = runner.invoke(
        app,
        [
            "verify",
            "python3 -c print(1)",
            "--target",
            str(target_dir),
            "--before-snapshot",
            str(snap_dir),
            "--after-snapshot",
            str(snap_dir),
            "--record",
            str(snapshot_dir),
        ],
    )

    assert result.exit_code == 0
    assert "Regressions detected" not in result.stdout


def test_verify_command_only_one_snapshot_flag_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        ["verify", "python3 -c print(1)", "--target", str(tmp_path), "--before-snapshot", "x"],
    )

    assert result.exit_code == 1
    assert "must be given together" in (result.stdout + (result.stderr or ""))


def test_verify_command_snapshot_missing_manifest_fails_clearly(tmp_path: Path) -> None:
    missing_a = tmp_path / "a"
    missing_b = tmp_path / "b"
    missing_a.mkdir()
    missing_b.mkdir()

    result = runner.invoke(
        app,
        [
            "verify",
            "python3 -c print(1)",
            "--target",
            str(tmp_path),
            "--before-snapshot",
            str(missing_a),
            "--after-snapshot",
            str(missing_b),
        ],
    )

    assert result.exit_code == 1
    assert "no manifest.json" in (result.stdout + (result.stderr or ""))


def test_execute_command_record_appends_to_snapshot(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    plan_file = _write_plan_file(tmp_path)
    approval_file = tmp_path / "approval.json"
    approval_file.write_text(
        json.dumps(
            {
                "actor": "human:test",
                "scope": "repository",
                "action": "create_local_branch_and_commit",
                "target": str(tmp_path),
                "permission_level": 4,
            }
        ),
        encoding="utf-8",
    )
    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()

    result = runner.invoke(
        app,
        [
            "execute",
            str(plan_file),
            str(tmp_path),
            "--approve",
            "--approval-file",
            str(approval_file),
            "--record",
            str(snapshot_dir),
        ],
    )

    assert result.exit_code == 0
    recorded = json.loads((snapshot_dir / "executions.json").read_text(encoding="utf-8"))
    assert len(recorded) == 1
    assert recorded[0]["applied"] is True
    assert recorded[0]["branch_name"] == "si/add-license"

    recorded_approvals = json.loads((snapshot_dir / "approvals.json").read_text(encoding="utf-8"))
    assert len(recorded_approvals) == 1
    assert recorded_approvals[0]["actor"] == "human:test"

    recorded_audit_log = json.loads((snapshot_dir / "audit_log.json").read_text(encoding="utf-8"))
    assert len(recorded_audit_log) == 1
    assert recorded_audit_log[0]["result"] == "allowed"
    # the actual approving actor, not fabricated
    assert recorded_audit_log[0]["actor"] == "human:test"
    assert recorded_audit_log[0]["action"] == "create_local_branch_and_commit"
    assert recorded_audit_log[0]["correlation_id"] == recorded[0]["commit_sha"]


def test_execute_command_denied_does_not_record_a_fabricated_approval(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    plan_file = _write_plan_file(tmp_path)
    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()

    result = runner.invoke(
        app,
        ["execute", str(plan_file), str(tmp_path), "--approve", "--record", str(snapshot_dir)],
    )

    assert result.exit_code == 1
    recorded = json.loads((snapshot_dir / "executions.json").read_text(encoding="utf-8"))
    assert recorded[0]["applied"] is False
    assert not (snapshot_dir / "approvals.json").exists()

    # A denied decision is still audited (with a generated correlation id,
    # since there is no commit to correlate it with) -- audit trail is not
    # conditional on the action having succeeded.
    recorded_audit_log = json.loads((snapshot_dir / "audit_log.json").read_text(encoding="utf-8"))
    assert recorded_audit_log[0]["result"] == "denied"
    assert recorded_audit_log[0]["actor"] == "system:cli"
    assert recorded_audit_log[0]["correlation_id"].startswith("correlation-")


def test_propose_command_record_appends_to_snapshot(tmp_path: Path) -> None:
    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()

    result = runner.invoke(app, ["propose", "Need X", "--record", str(snapshot_dir)])

    assert result.exit_code == 0
    recorded = json.loads((snapshot_dir / "proposals.json").read_text(encoding="utf-8"))
    assert len(recorded) == 1
    assert recorded[0]["problem"] == "Need X"


def test_research_command_record_appends_to_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = {"items": [{"full_name": "psf/black", "html_url": "https://github.com/psf/black"}]}

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(response).encode()

    monkeypatch.setattr("system_intelligence.research.github._default_http_get", _fake_http_get)
    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()

    result = runner.invoke(
        app,
        [
            "research",
            "q",
            "--cache-dir",
            str(tmp_path / "cache"),
            "--record",
            str(snapshot_dir),
        ],
    )

    assert result.exit_code == 0
    recorded = json.loads((snapshot_dir / "research.json").read_text(encoding="utf-8"))
    assert len(recorded) == 1
    assert recorded[0]["identifier"] == "psf/black"


def _fake_pypi_response(name: str, version: str) -> dict[str, object]:
    return {"info": {"version": version}}


def test_check_updates_command_reports_review_required(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )

    result = runner.invoke(app, ["check-updates", str(target_dir)])

    assert result.exit_code == 0
    assert "pydantic" in result.stdout
    assert "current: 2.0.0" in result.stdout
    assert "available: 2.9.0" in result.stdout
    assert "review_required" in result.stdout
    # Without --check-vulnerabilities, no vulnerability lookup is attempted
    # at all -- confirmed here by never mocking OSV's endpoint and still
    # getting a clean pass with no advisory output.
    assert "known vulnerabilities" not in result.stdout


def test_check_updates_command_check_vulnerabilities_reports_advisory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    def _fake_http_post(url: str, headers: dict[str, str], data: bytes) -> tuple[int, bytes]:
        body = json.loads(data)
        if body["version"] == "2.0.0":
            vuln = {"id": "GHSA-test", "summary": "x", "database_specific": {"severity": "HIGH"}}
            return 200, json.dumps({"vulns": [vuln]}).encode()
        return 200, b"{}"

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )
    monkeypatch.setattr(
        "system_intelligence.research.providers.osv._default_http_post", _fake_http_post
    )

    result = runner.invoke(app, ["check-updates", str(target_dir), "--check-vulnerabilities"])

    assert result.exit_code == 0
    assert "known vulnerabilities (current version): GHSA-test (HIGH)" in result.stdout
    assert "known vulnerabilities (available version)" not in result.stdout


def test_check_updates_command_propose_prints_proposal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )

    result = runner.invoke(app, ["check-updates", str(target_dir), "--propose"])

    assert result.exit_code == 0
    assert "Proposal (component_update)" in result.stdout
    assert "pydantic" in result.stdout


def test_check_updates_command_record_appends_proposal_to_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )
    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()

    result = runner.invoke(app, ["check-updates", str(target_dir), "--record", str(snapshot_dir)])

    assert result.exit_code == 0
    recorded = json.loads((snapshot_dir / "proposals.json").read_text(encoding="utf-8"))
    assert len(recorded) == 1
    assert recorded[0]["kind"] == "component_update"


def test_check_updates_command_shows_release_date_when_known(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        response = _fake_pypi_response("pydantic", "2.9.0")
        response["releases"] = {"2.9.0": [{"upload_time_iso_8601": "2026-01-15T00:00:00.000000Z"}]}
        return 200, json.dumps(response).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )

    result = runner.invoke(app, ["check-updates", str(target_dir)])

    assert result.exit_code == 0
    assert "available: 2.9.0 (released 2026-01-15)" in result.stdout
    why_line = next(line for line in result.stdout.splitlines() if line.strip().startswith("why:"))
    assert "(released 2026-01-15)" in why_line


def test_check_updates_command_prints_recommendation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )

    result = runner.invoke(app, ["check-updates", str(target_dir)])

    assert result.exit_code == 0
    assert "1 recommendation(s):" in result.stdout
    assert "Update pydantic from 2.0.0 to 2.9.0." in result.stdout


def test_check_updates_command_prints_expected_benefit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`Recommendation.expected_benefit` is a first-class, design-mandated
    part of the Recommendation contract (docs/design/docs/04-domain-
    model.md), populated by every recommendation-producing code path --
    but this command's own echo loop never printed it, alongside
    effort/risk/confidence which it already does."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )

    result = runner.invoke(app, ["check-updates", str(target_dir)])

    assert result.exit_code == 0
    assert "expected benefit: Resolves an available update for pydantic" in result.stdout


def test_check_updates_command_prints_required_approval_level(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`Recommendation.required_approval_level` is a first-class, design-
    mandated part of the Recommendation contract (docs/design/docs/04-
    domain-model.md's "approval requirement"), populated by every
    recommendation-producing code path -- but this command's own echo
    loop never printed it, the same sibling-field gap the
    `expected_benefit` fix immediately above just closed."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )

    result = runner.invoke(app, ["check-updates", str(target_dir)])

    assert result.exit_code == 0
    assert "required approval: RECOMMEND" in result.stdout


def test_check_updates_command_record_appends_recommendation_to_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )
    snapshot_dir = tmp_path / "snap"
    snapshot_dir.mkdir()

    result = runner.invoke(app, ["check-updates", str(target_dir), "--record", str(snapshot_dir)])

    assert result.exit_code == 0
    recorded = json.loads((snapshot_dir / "recommendations.json").read_text(encoding="utf-8"))
    assert len(recorded) == 1
    assert recorded[0]["objective"] == "Update pydantic from 2.0.0 to 2.9.0."


def test_check_updates_command_plan_out_writes_change_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )
    plan_out = tmp_path / "plans"

    result = runner.invoke(app, ["check-updates", str(target_dir), "--plan-out", str(plan_out)])

    assert result.exit_code == 0
    plan_files = list(plan_out.glob("*.json"))
    assert len(plan_files) == 1
    plan = json.loads(plan_files[0].read_text(encoding="utf-8"))
    expected_content = (
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.9.0"]\n'
    )
    assert plan["branch_name"] == "si/update-pydantic-to-2.9.0"
    assert plan["files"] == {"pyproject.toml": expected_content}
    assert plan["required_permission_level"] == "CREATE_BRANCH_OR_DRAFT_PR"


def test_check_updates_command_plan_out_writes_change_plan_for_github_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--plan-out` previously passed the raw, unresolved CLI target string
    straight to `change_plan_for_component_update` as the repository root,
    instead of the actual resolved root `discover_local_repository` already
    computed (`discovery.snapshot.target.locator` -- the same value every
    other consumer, e.g. `analysis/engine.py`, reads). For a local path
    this happened to be identical to the resolved root, so it went
    unnoticed; for a GitHub target (explicitly supported by this command's
    own `_TARGET_ARGUMENT`), the raw spec (`"octocat/demo-repo"`) is not a
    real directory, so every plan silently failed to build with no
    indication the cause was the target type rather than a genuinely
    non-deterministic verdict."""
    clone_dir = tmp_path / "cloned"
    clone_dir.mkdir()
    (clone_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "system_intelligence.discovery.target.clone_github_repository", lambda _spec: clone_dir
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )
    plan_out = tmp_path / "plans"

    result = runner.invoke(app, ["check-updates", "octocat/demo-repo", "--plan-out", str(plan_out)])

    assert result.exit_code == 0
    plan_files = list(plan_out.glob("*.json"))
    assert len(plan_files) == 1
    plan = json.loads(plan_files[0].read_text(encoding="utf-8"))
    assert plan["branch_name"] == "si/update-pydantic-to-2.9.0"


def test_check_updates_command_plan_out_writes_change_plan_for_npm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "package.json").write_text(
        '{\n  "dependencies": {\n    "left-pad": "1.2.3"\n  }\n}\n', encoding="utf-8"
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        response = {
            "dist-tags": {"latest": "1.3.0"},
            "versions": {"1.3.0": {}},
            "time": {"1.3.0": "2026-01-01T00:00:00.000Z"},
        }
        return 200, json.dumps(response).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.npm._default_http_get", _fake_http_get
    )
    plan_out = tmp_path / "plans"

    result = runner.invoke(app, ["check-updates", str(target_dir), "--plan-out", str(plan_out)])

    assert result.exit_code == 0
    plan_files = list(plan_out.glob("*.json"))
    assert len(plan_files) == 1
    plan = json.loads(plan_files[0].read_text(encoding="utf-8"))
    expected_content = '{\n  "dependencies": {\n    "left-pad": "1.3.0"\n  }\n}\n'
    assert plan["branch_name"] == "si/update-left-pad-to-1.3.0"
    assert plan["files"] == {"package.json": expected_content}
    assert plan["required_permission_level"] == "CREATE_BRANCH_OR_DRAFT_PR"


def test_check_updates_plan_out_end_to_end_through_execute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The full deterministic loop: check-updates --plan-out -> execute --approve
    actually patches the manifest on disk, with no hand-written plan.json."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )
    _init_repo(target_dir)

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )
    plan_out = tmp_path / "plans"
    runner.invoke(app, ["check-updates", str(target_dir), "--plan-out", str(plan_out)])
    plan_file = next(plan_out.glob("*.json"))

    approval_file = tmp_path / "approval.json"
    approval_file.write_text(
        json.dumps(
            {
                "actor": "human:test",
                "scope": "repository",
                "action": "create_local_branch_and_commit",
                "target": str(target_dir),
                "permission_level": 4,
            }
        ),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "execute",
            str(plan_file),
            str(target_dir),
            "--approve",
            "--approval-file",
            str(approval_file),
        ],
    )

    expected_content = (
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.9.0"]\n'
    )
    assert result.exit_code == 0
    assert "Applied: branch 'si/update-pydantic-to-2.9.0'" in result.stdout
    assert (target_dir / "pyproject.toml").read_text(encoding="utf-8") == expected_content


def test_check_updates_command_reports_source_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _raise(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        raise OSError("no network")

    monkeypatch.setattr("system_intelligence.research.providers.pypi._default_http_get", _raise)

    result = runner.invoke(app, ["check-updates", str(target_dir)])

    assert result.exit_code == 0
    assert "could not be completed" in result.stdout


def test_check_updates_command_reports_cargo_dependency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "Cargo.toml").write_text(
        '[package]\nname = "x"\nversion = "0.1.0"\n[dependencies]\nserde = "=1.0.0"\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        response = {"crate": {"max_stable_version": "1.0.219"}, "versions": []}
        return 200, json.dumps(response).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.crates_io._default_http_get", _fake_http_get
    )

    result = runner.invoke(app, ["check-updates", str(target_dir)])

    assert result.exit_code == 0
    assert "serde" in result.stdout
    assert "current: 1.0.0" in result.stdout
    assert "available: 1.0.219" in result.stdout


def test_check_updates_command_reports_go_dependency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "go.mod").write_text(
        "module example.com/x\n\ngo 1.21\n\nrequire golang.org/x/crypto v0.7.0\n",
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps({"Version": "v0.31.0"}).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.go_proxy._default_http_get", _fake_http_get
    )

    result = runner.invoke(app, ["check-updates", str(target_dir)])

    assert result.exit_code == 0
    assert "golang.org/x/crypto" in result.stdout
    assert "current: v0.7.0" in result.stdout
    assert "available: v0.31.0" in result.stdout


def test_check_updates_command_no_matching_provider(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "Cargo.toml").write_text('[package]\nname = "x"\n', encoding="utf-8")

    result = runner.invoke(app, ["check-updates", str(target_dir)])

    assert result.exit_code == 0
    assert "No dependencies found in an ecosystem with a configured update provider" in (
        result.stdout
    )


def test_check_updates_command_missing_target_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["check-updates", str(tmp_path / "nope")])

    assert result.exit_code == 1
    assert "does not exist" in result.stdout + (result.stderr or "")


def test_dashboard_command_writes_html_and_snapshot(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "README.md").write_text("# Hi\n", encoding="utf-8")
    out_dir = tmp_path / "out"

    result = runner.invoke(app, ["dashboard", str(target_dir), "--out", str(out_dir)])

    assert result.exit_code == 0
    dashboard_html = (out_dir / "dashboard.html").read_text(encoding="utf-8")
    assert "<!doctype html>" in dashboard_html
    assert 'id="si-dashboard-data"' in dashboard_html
    assert len(list(out_dir.glob("snapshot-*/manifest.json"))) == 1


def test_dashboard_command_missing_target_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["dashboard", str(tmp_path / "nope")])

    assert result.exit_code == 1
    assert "does not exist" in result.stdout + (result.stderr or "")


def test_dashboard_command_compare_with_populates_changes(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()

    before_out = tmp_path / "before"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(before_out)])
    before_dir = next(before_out.glob("snapshot-*"))

    (target_dir / "README.md").write_text("# Hi\n", encoding="utf-8")
    out_dir = tmp_path / "out"

    result = runner.invoke(
        app,
        [
            "dashboard",
            str(target_dir),
            "--out",
            str(out_dir),
            "--compare-with",
            str(before_dir),
        ],
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    assert dashboard_json["overview"]["has_previous_snapshot"] is True


def test_dashboard_command_compare_with_surfaces_recorded_proposals(tmp_path: Path) -> None:
    """--record accumulates into a snapshot dir; --compare-with is how the
    dashboard actually reads that accumulator back — without it, a
    freshly-scanned snapshot has empty proposals/executions/etc. by
    construction, regardless of what was ever --record'ed anywhere."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()

    snap_out = tmp_path / "snap"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(snap_out)])
    snap_dir = next(snap_out.glob("snapshot-*"))

    propose_result = runner.invoke(app, ["propose", "Need X", "--record", str(snap_dir)])
    assert propose_result.exit_code == 0

    out_dir = tmp_path / "out"
    result = runner.invoke(
        app,
        ["dashboard", str(target_dir), "--out", str(out_dir), "--compare-with", str(snap_dir)],
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    assert dashboard_json["overview"]["proposal_count"] == 1
    assert dashboard_json["proposals"][0]["problem"] == "Need X"


def test_dashboard_command_without_compare_with_never_shows_recorded_data(tmp_path: Path) -> None:
    """The inverse of the above: no --compare-with means no accumulator was
    read, so proposals/executions stay empty even if some exist on disk
    elsewhere — a fresh scan must never silently show stale prior state."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()

    snap_out = tmp_path / "snap"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(snap_out)])
    snap_dir = next(snap_out.glob("snapshot-*"))
    runner.invoke(app, ["propose", "Need X", "--record", str(snap_dir)])

    out_dir = tmp_path / "out"
    result = runner.invoke(app, ["dashboard", str(target_dir), "--out", str(out_dir)])

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    assert dashboard_json["overview"]["proposal_count"] == 0


def test_dashboard_command_compare_with_derives_trust_level_from_research(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end P1-4 wiring: `si research --record` accumulates a
    ResearchResult identifying the same repository `si diagnose` discovers;
    `si dashboard --compare-with` must derive `Component.trust_level` from
    it (COMMUNITY, licensed + not archived) rather than leaving it UNKNOWN."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()

    snap_out = tmp_path / "snap"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(snap_out)])
    snap_dir = next(snap_out.glob("snapshot-*"))

    response = {
        "items": [
            {
                # "target_dir.name" is "target" -- the repo-name suffix must
                # match the locally discovered Repository's own short name.
                "full_name": "someowner/target",
                "html_url": "https://github.com/someowner/target",
                "license": {"spdx_id": "MIT"},
                "pushed_at": "2026-08-01T00:00:00Z",
                "stargazers_count": 1,
                "archived": False,
            }
        ]
    }

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(response).encode()

    monkeypatch.setattr("system_intelligence.research.github._default_http_get", _fake_http_get)

    research_result = runner.invoke(
        app,
        [
            "research",
            "target",
            "--record",
            str(snap_dir),
            "--cache-dir",
            str(tmp_path / "cache"),
        ],
    )
    assert research_result.exit_code == 0

    out_dir = tmp_path / "out"
    result = runner.invoke(
        app,
        ["dashboard", str(target_dir), "--out", str(out_dir), "--compare-with", str(snap_dir)],
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    repository = next(c for c in dashboard_json["components"] if c["kind"] == "repository")
    assert repository["trust_level"] == "community"


def test_dashboard_command_compare_with_surfaces_component_scoped_verification(
    tmp_path: Path,
) -> None:
    """`si verify --component <id> --record` attaches a Verification to a
    specific discovered Component; `si dashboard --compare-with` must
    surface it in the rendered snapshot's verifications list."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()

    snap_out = tmp_path / "snap"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(snap_out)])
    snap_dir = next(snap_out.glob("snapshot-*"))
    components = json.loads((snap_dir / "components.json").read_text(encoding="utf-8"))
    repository_id = next(c["id"] for c in components if c["kind"] == "repository")

    verify_result = runner.invoke(
        app,
        [
            "verify",
            "python3 -c print(1)",
            "--target",
            str(target_dir),
            "--component",
            repository_id,
            "--record",
            str(snap_dir),
        ],
    )
    assert verify_result.exit_code == 0

    out_dir = tmp_path / "out"
    result = runner.invoke(
        app,
        ["dashboard", str(target_dir), "--out", str(out_dir), "--compare-with", str(snap_dir)],
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    assert len(dashboard_json["verifications"]) == 1
    assert dashboard_json["verifications"][0]["component_id"] == repository_id


def test_dashboard_command_compare_with_missing_manifest_fails_clearly(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    bad_compare = tmp_path / "not-a-snapshot"
    bad_compare.mkdir()

    result = runner.invoke(app, ["dashboard", str(target_dir), "--compare-with", str(bad_compare)])

    assert result.exit_code == 1
    assert "no manifest.json" in result.stdout + (result.stderr or "")


def test_dashboard_command_check_updates_populates_update_intelligence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )
    out_dir = tmp_path / "out"

    result = runner.invoke(
        app, ["dashboard", str(target_dir), "--out", str(out_dir), "--check-updates"]
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    assert dashboard_json["overview"]["has_update_check"] is True
    assert dashboard_json["overview"]["update_assessment_count"] == 1
    # --check-updates alone never triggers the OSV lookup -- confirmed here
    # by never mocking its endpoint and still getting a clean pass.
    assert dashboard_json["update_assessments"][0]["current_version_advisories"] == []


def test_dashboard_command_check_updates_merges_recommendation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An actionable Update Intelligence verdict must reach the dashboard's
    Recommendations screen, not just the separate update-check section --
    otherwise a user browsing Recommendations never sees it."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )
    out_dir = tmp_path / "out"

    result = runner.invoke(
        app, ["dashboard", str(target_dir), "--out", str(out_dir), "--check-updates"]
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    objectives = [r["objective"] for r in dashboard_json["recommendations"]]
    assert "Update pydantic from 2.0.0 to 2.9.0." in objectives


def test_dashboard_command_compare_with_surfaces_recorded_update_recommendation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`si check-updates --record` appends an actionable verdict's
    Recommendation to `recommendations.json` (see
    `test_check_updates_command_record_appends_recommendation_to_snapshot`),
    and `check_updates()`'s own docstring promises `si dashboard
    --compare-with` then surfaces it -- but a fresh `dashboard()` run
    unconditionally overwrites `snapshot.recommendations` with only
    Finding-based ones before the `--compare-with` merge, and that merge
    block never included `recommendations` among the fields it folds in
    from the accumulator (unlike proposals/executions/verification/
    approvals/research, all merged there already), so the recorded update
    recommendation silently never reached the dashboard at all."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )

    snap_out = tmp_path / "snap"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(snap_out)])
    snap_dir = next(snap_out.glob("snapshot-*"))

    check_result = runner.invoke(app, ["check-updates", str(target_dir), "--record", str(snap_dir)])
    assert check_result.exit_code == 0

    out_dir = tmp_path / "out"
    result = runner.invoke(
        app,
        ["dashboard", str(target_dir), "--out", str(out_dir), "--compare-with", str(snap_dir)],
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    objectives = [r["objective"] for r in dashboard_json["recommendations"]]
    assert "Update pydantic from 2.0.0 to 2.9.0." in objectives


def test_dashboard_command_compare_with_surfaces_recorded_audit_log(tmp_path: Path) -> None:
    """`si execute --record` appends a real `AuditLogEntry` to
    `audit_log.json` (see `test_execute_command_record_appends_to_
    snapshot`) -- the same accumulated-audit-trail record type as
    Proposals/Executions/Verifications/Approvals/Research, all of which
    `si dashboard --compare-with` already merges in. But `audit_log` was
    the one field never added to `DashboardData` at all (unlike
    `recommendations`, which had the same bug fixed separately), so the
    recorded audit trail never reached the dashboard in any form."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    _init_repo(target_dir)
    plan_file = _write_plan_file(target_dir)
    approval_file = target_dir / "approval.json"
    approval_file.write_text(
        json.dumps(
            {
                "actor": "human:test",
                "scope": "repository",
                "action": "create_local_branch_and_commit",
                "target": str(target_dir),
                "permission_level": 4,
            }
        ),
        encoding="utf-8",
    )

    snap_out = tmp_path / "snap"
    runner.invoke(app, ["diagnose", str(target_dir), "--out", str(snap_out)])
    snap_dir = next(snap_out.glob("snapshot-*"))

    execute_result = runner.invoke(
        app,
        [
            "execute",
            str(plan_file),
            str(target_dir),
            "--approve",
            "--approval-file",
            str(approval_file),
            "--record",
            str(snap_dir),
        ],
    )
    assert execute_result.exit_code == 0

    out_dir = tmp_path / "out"
    result = runner.invoke(
        app,
        ["dashboard", str(target_dir), "--out", str(out_dir), "--compare-with", str(snap_dir)],
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    correlation_ids = [a["correlation_id"] for a in dashboard_json["audit_log"]]
    assert len(correlation_ids) == 1


def test_dashboard_command_check_vulnerabilities_populates_advisories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0.1"\ndependencies = ["pydantic==2.0.0"]\n',
        encoding="utf-8",
    )

    def _fake_http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, json.dumps(_fake_pypi_response("pydantic", "2.9.0")).encode()

    def _fake_http_post(url: str, headers: dict[str, str], data: bytes) -> tuple[int, bytes]:
        return 200, json.dumps({"vulns": [{"id": "GHSA-test", "summary": "x"}]}).encode()

    monkeypatch.setattr(
        "system_intelligence.research.providers.pypi._default_http_get", _fake_http_get
    )
    monkeypatch.setattr(
        "system_intelligence.research.providers.osv._default_http_post", _fake_http_post
    )
    out_dir = tmp_path / "out"

    result = runner.invoke(
        app,
        [
            "dashboard",
            str(target_dir),
            "--out",
            str(out_dir),
            "--check-updates",
            "--check-vulnerabilities",
        ],
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    advisories = dashboard_json["update_assessments"][0]["current_version_advisories"]
    assert advisories == [
        {"id": "GHSA-test", "summary": "x", "severity": None, "aliases": [], "url": None}
    ]


def test_dashboard_command_check_vulnerabilities_without_check_updates_is_ignored(
    tmp_path: Path,
) -> None:
    """--check-vulnerabilities has nothing to attach to without
    --check-updates -- it must not fail, just be a no-op."""
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    out_dir = tmp_path / "out"

    result = runner.invoke(
        app, ["dashboard", str(target_dir), "--out", str(out_dir), "--check-vulnerabilities"]
    )

    assert result.exit_code == 0
    dashboard_json = json.loads(
        (out_dir / "dashboard.html")
        .read_text(encoding="utf-8")
        .split('id="si-dashboard-data">', 1)[1]
        .split("</script>", 1)[0]
    )
    assert dashboard_json["overview"]["has_update_check"] is False


_CONTRACT_FIXTURES = Path(__file__).parent.parent / "fixtures" / "contracts"


def test_diagnose_without_contract_sources_reports_no_contract_findings(tmp_path: Path) -> None:
    result = runner.invoke(app, ["diagnose", str(tmp_path)])

    assert result.exit_code == 0
    assert "Capability contract" not in result.stdout


def test_diagnose_contract_files_surface_artifacts_and_ingest_schema_problems(
    tmp_path: Path,
) -> None:
    """ECOSYSTEM_ROADMAP.md step 1's 'done when'."""
    out = tmp_path / "out"
    result = runner.invoke(
        app,
        [
            "diagnose",
            str(tmp_path),
            "--contract-file",
            str(_CONTRACT_FIXTURES / "artifacts-skill-0.3.0.contract.json"),
            "--contract-file",
            str(_CONTRACT_FIXTURES / "ingest-skill-0.1.0.contract.json"),
            "--contract-file",
            str(_CONTRACT_FIXTURES / "ingest-skill-0.1.x.contract.json"),
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 0, result.stdout
    assert "artifacts-skill-0.3.0.contract.json does not match" in result.stdout
    assert "matches none of the anyOf alternatives" in result.stdout
    assert "at /skill: expected object, got string" in result.stdout
    assert "ingest-skill-0.1.x.contract.json" not in result.stdout

    [snapshot_dir] = out.iterdir()
    findings = json.loads((snapshot_dir / "findings.json").read_text(encoding="utf-8"))
    categories = [f["category"] for f in findings]
    assert categories.count("capability_contract_violation") == 4


def test_diagnose_contract_command_is_run_and_validated(tmp_path: Path) -> None:
    command = shlex.join([sys.executable, "-c", 'print(\'{"id": "x", "skill": "x"}\')'])

    result = runner.invoke(app, ["diagnose", str(tmp_path), "--contract-command", command])

    assert result.exit_code == 0, result.stdout
    assert "at /skill: expected object, got string" in result.stdout


def test_diagnose_reads_the_targets_own_contract_declaration(tmp_path: Path) -> None:
    (tmp_path / ".si").mkdir()
    (tmp_path / ".si" / "contracts.json").write_text(
        '{"contracts": [{"path": "contract.json"}]}', encoding="utf-8"
    )
    (tmp_path / "contract.json").write_text('{"skill_id": "x"}', encoding="utf-8")

    result = runner.invoke(app, ["diagnose", str(tmp_path)])

    assert result.exit_code == 0
    assert "Capability contract from contract.json declares no capabilities" in result.stdout


def test_diagnose_custom_contract_schema(tmp_path: Path) -> None:
    schema = tmp_path / "schema.json"
    schema.write_text('{"type": "object", "required": ["name"]}', encoding="utf-8")
    contract = tmp_path / "c.json"
    contract.write_text('{"provides": [1]}', encoding="utf-8")

    result = runner.invoke(
        app,
        ["diagnose", str(tmp_path), "--contract-file", str(contract)]
        + ["--contract-schema", str(schema)],
    )

    assert result.exit_code == 0, result.stdout
    assert f"does not match {schema} at /: missing required property 'name'" in result.stdout


def test_diagnose_unsupported_contract_schema_fails_clearly(tmp_path: Path) -> None:
    schema = tmp_path / "schema.json"
    schema.write_text('{"type": "string", "pattern": "^a"}', encoding="utf-8")

    result = runner.invoke(app, ["diagnose", str(tmp_path), "--contract-schema", str(schema)])

    assert result.exit_code == 1
    assert "unsupported keyword 'pattern'" in result.stdout + (result.stderr or "")


def test_diagnose_unbalanced_contract_command_fails_clearly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["diagnose", str(tmp_path), "--contract-command", "tool 'open"])

    assert result.exit_code == 1
    assert "--contract-command" in result.stdout + (result.stderr or "")


def test_watch_contract_findings_do_not_drift_between_identical_runs(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    args = [
        "watch",
        str(target),
        "--state-dir",
        str(tmp_path / "state"),
        "--contract-file",
        str(_CONTRACT_FIXTURES / "ingest-skill-0.1.0.contract.json"),
    ]

    assert runner.invoke(app, args).exit_code == 0
    second = runner.invoke(app, args)

    assert second.exit_code == 0
    assert "No drift detected" in second.stdout


_OWNERSHIP_FIXTURES = Path(__file__).parent.parent / "fixtures" / "ownership"


def _ownership_target(root: Path, ecosystem: str) -> None:
    """A target shaped like the OS checkout: its ecosystem.json plus an ffmpeg-skill contract."""
    (root / ".si").mkdir(parents=True)
    (root / "ecosystem.json").write_text(
        (_OWNERSHIP_FIXTURES / ecosystem).read_text(encoding="utf-8"), encoding="utf-8"
    )
    (root / "ffmpeg.contract.json").write_text(
        (_OWNERSHIP_FIXTURES / "ffmpeg-skill-2.22.1.provides.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (root / ".si" / "contracts.json").write_text(
        '{"contracts": [{"path": "ffmpeg.contract.json"}]}', encoding="utf-8"
    )
    (root / ".si" / "ownership.json").write_text(
        json.dumps(
            {
                "maps": [{"path": "ecosystem.json"}],
                "job_capabilities": {"配信プラットフォーム仕様": ["ffmpeg-skill.export"]},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_diagnose_without_ownership_sources_reports_no_ownership_findings(tmp_path: Path) -> None:
    out = tmp_path / "out"
    (tmp_path / "t").mkdir()

    result = runner.invoke(app, ["diagnose", str(tmp_path / "t"), "--out", str(out)])

    assert result.exit_code == 0
    [snapshot_dir] = out.iterdir()
    findings = json.loads((snapshot_dir / "findings.json").read_text(encoding="utf-8"))
    assert not [f for f in findings if f["category"].startswith("ownership_")]


def test_diagnose_finds_the_publish_ffmpeg_platform_table_overlap(tmp_path: Path) -> None:
    """ECOSYSTEM_ROADMAP.md step 2's 'done when'."""
    target = tmp_path / "os"
    _ownership_target(target, "ecosystem-6e17ae9.json")
    out = tmp_path / "out"

    result = runner.invoke(app, ["diagnose", str(target), "--out", str(out)])

    assert result.exit_code == 0, result.stdout
    assert (
        "'配信プラットフォーム仕様' is owned by publish-skill (ecosystem.json), but the "
        "capability contract from ffmpeg.contract.json (ffmpeg-skill) provides "
        "'ffmpeg-skill.export'" in result.stdout
    )
    [snapshot_dir] = out.iterdir()
    capabilities = json.loads((snapshot_dir / "capabilities.json").read_text(encoding="utf-8"))
    assert {c["name"] for c in capabilities} >= {"ffmpeg-skill.export", "ffmpeg-skill.check"}


def test_diagnose_ownership_map_option_reads_the_current_map(tmp_path: Path) -> None:
    target = tmp_path / "skill"
    target.mkdir()

    result = runner.invoke(
        app,
        ["diagnose", str(target)]
        + ["--ownership-map", str(_OWNERSHIP_FIXTURES / "ecosystem-ae8304e.json")],
    )

    assert result.exit_code == 0, result.stdout
    assert "'NLE連携(タイムライン受け渡し)' has no active owner" in result.stdout
    assert "is owned by 2 components" not in result.stdout


def test_watch_ownership_findings_do_not_drift_between_identical_runs(tmp_path: Path) -> None:
    target = tmp_path / "os"
    _ownership_target(target, "ecosystem-6e17ae9.json")
    args = ["watch", str(target), "--state-dir", str(tmp_path / "state")]

    assert runner.invoke(app, args).exit_code == 0
    second = runner.invoke(app, args)

    assert second.exit_code == 0
    assert "No drift detected" in second.stdout


# --- --read-only (ADR-013) ---------------------------------------------------


def _output(result: object) -> str:
    return result.stdout + (result.stderr or "")  # type: ignore[attr-defined]


def _git_branches(path: Path) -> str:
    return subprocess.run(
        ["git", "branch"],
        cwd=path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        (["improve", "."], "improvement plan"),
        (["propose", "need a cache"], "proposals"),
        (["execute", "plan.json"], "branches and commits"),
        (["verify", "pytest"], "inside the target checkout"),
    ],
)
def test_read_only_refuses_improvement_and_execution_commands(args: list[str], reason: str) -> None:
    result = runner.invoke(app, ["--read-only", *args])

    assert result.exit_code == 1
    assert f"--read-only refuses 'si {args[0]}'" in _output(result)
    assert reason in _output(result)


def test_read_only_execute_with_approval_changes_nothing(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    plan_file = _write_plan_file(tmp_path)
    approval_file = tmp_path / "approval.json"
    approval_file.write_text(
        json.dumps(
            {
                "actor": "human:test",
                "scope": "repository",
                "action": "create_local_branch_and_commit",
                "target": str(tmp_path),
                "permission_level": 4,
            }
        ),
        encoding="utf-8",
    )
    before = _git_branches(tmp_path)

    result = runner.invoke(
        app,
        ["--read-only", "execute", str(plan_file), str(tmp_path)]
        + ["--approve", "--approval-file", str(approval_file)],
    )

    assert result.exit_code == 1
    assert "Plan preview" not in result.stdout
    assert not (tmp_path / "LICENSE").exists()
    assert _git_branches(tmp_path) == before


def test_read_only_is_also_set_by_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SI_READ_ONLY", "1")

    result = runner.invoke(app, ["improve", str(tmp_path)])

    assert result.exit_code == 1
    assert "--read-only refuses 'si improve'" in _output(result)


def test_read_only_environment_can_be_switched_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SI_READ_ONLY", "0")

    result = runner.invoke(app, ["improve", str(tmp_path)])

    assert result.exit_code == 0
    assert "recommendation(s)" in result.stdout


@pytest.mark.parametrize(
    ("option", "reason"),
    [(["--propose"], "update proposals"), (["--plan-out"], "ChangePlans")],
)
def test_read_only_refuses_check_updates_improvement_options(
    tmp_path: Path, option: list[str], reason: str
) -> None:
    args = [*option, str(tmp_path / "plans")] if option == ["--plan-out"] else option
    result = runner.invoke(app, ["--read-only", "check-updates", str(tmp_path), *args])

    assert result.exit_code == 1
    assert f"--read-only refuses 'si check-updates {option[0]}'" in _output(result)
    assert reason in _output(result)
    assert not (tmp_path / "plans").exists()


def test_read_only_check_updates_assessment_still_runs(tmp_path: Path) -> None:
    result = runner.invoke(app, ["--read-only", "check-updates", str(tmp_path)])

    assert result.exit_code == 0, _output(result)
    assert "--read-only refuses" not in _output(result)


def test_read_only_audit_commands_still_run(tmp_path: Path) -> None:
    """The OS audit's own commands: diagnose --out and watch --state-dir."""
    target = tmp_path / "target"
    target.mkdir()

    diagnose = runner.invoke(
        app, ["--read-only", "diagnose", str(target), "--out", str(tmp_path / "out")]
    )
    watch = runner.invoke(
        app, ["--read-only", "watch", str(target), "--state-dir", str(tmp_path / "state")]
    )
    plan = runner.invoke(app, ["--read-only", "plan", "--list"])

    assert diagnose.exit_code == 0, _output(diagnose)
    assert len(list((tmp_path / "out").iterdir())) == 1
    assert watch.exit_code == 0, _output(watch)
    assert "recording this scan as the baseline" in watch.stdout
    assert plan.exit_code == 0
    assert list(target.iterdir()) == []


_DRIFT_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "roadmap_drift"


def _drift_args(*extra: str) -> list[str]:
    return [
        "roadmap-drift",
        str(_DRIFT_FIXTURE / "ecosystem.json"),
        "--checkouts",
        str(_DRIFT_FIXTURE / "checkouts"),
        "--pulls",
        str(_DRIFT_FIXTURE / "pulls"),
        *extra,
    ]


def test_roadmap_drift_prints_a_table_with_the_three_fixture_findings() -> None:
    result = runner.invoke(app, _drift_args())

    assert result.exit_code == 0, _output(result)
    assert "3 findings (a: 1, b: 1, b candidates: 0, c: 1)" in result.stdout
    assert "| a | alpha-skill | 2 | certain |" in result.stdout
    assert "| b | alpha-skill | 3 | certain |" in result.stdout
    assert "| c | alpha-skill | 3 | certain |" in result.stdout


def test_roadmap_drift_json_and_out_are_the_same_deterministic_report(tmp_path: Path) -> None:
    out = tmp_path / "reports" / "drift.json"

    first = runner.invoke(app, _drift_args("--json", "--out", str(out)))
    second = runner.invoke(app, _drift_args("--json"))

    assert first.exit_code == 0, _output(first)
    assert first.stdout == second.stdout
    assert out.read_bytes() == first.stdout.encode("utf-8")
    assert b"\r\n" not in out.read_bytes()
    report = json.loads(first.stdout)
    assert [(f["check"], f["repo"], f["step"]) for f in report["findings"]] == [
        ("a", "alpha-skill", 2),
        ("b", "alpha-skill", 3),
        ("c", "alpha-skill", 3),
    ]
    assert report["findings"][1]["evidence"][1]["pr_url"] == (
        "https://github.com/example/alpha-skill/pull/3"
    )


def test_roadmap_drift_runs_under_read_only(tmp_path: Path) -> None:
    out = tmp_path / "drift.json"

    result = runner.invoke(app, ["--read-only", *_drift_args("--out", str(out))])

    assert result.exit_code == 0, _output(result)
    assert "--read-only refuses" not in _output(result)
    assert f"Report written to {out}" in result.stdout
    assert out.is_file()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["roadmap-drift", "ecosystem.json"], "exactly one of --checkouts DIR or --github"),
        (
            ["roadmap-drift", "ecosystem.json", "--github", "--checkouts", "."],
            "exactly one of --checkouts DIR or --github",
        ),
        (
            ["roadmap-drift", "ecosystem.json", "--github", "--pulls", "."],
            "--pulls is for --checkouts runs",
        ),
    ],
)
def test_roadmap_drift_needs_one_source(args: list[str], message: str) -> None:
    result = runner.invoke(app, args)

    assert result.exit_code == 1
    assert message in _output(result)


def test_roadmap_drift_reports_an_unusable_ecosystem_file(tmp_path: Path) -> None:
    broken = tmp_path / "ecosystem.json"
    broken.write_text("{", encoding="utf-8")
    empty = tmp_path / "empty.json"
    empty.write_text('{"components": []}', encoding="utf-8")

    unreadable = runner.invoke(app, ["roadmap-drift", str(broken), "--checkouts", str(tmp_path)])
    no_repos = runner.invoke(app, ["roadmap-drift", str(empty), "--checkouts", str(tmp_path)])
    missing_dir = runner.invoke(
        app,
        ["roadmap-drift", str(_DRIFT_FIXTURE / "ecosystem.json"), "--checkouts", "missing-dir"],
    )

    assert unreadable.exit_code == 1
    assert "not valid JSON" in _output(unreadable)
    assert no_repos.exit_code == 1
    assert "lists no repositories" in _output(no_repos)
    assert missing_dir.exit_code == 1
    assert "is not a directory" in _output(missing_dir)


def test_roadmap_drift_github_needs_an_owner(tmp_path: Path) -> None:
    ecosystem = tmp_path / "ecosystem.json"
    ecosystem.write_text('{"components": [{"repo": "alpha"}]}', encoding="utf-8")

    result = runner.invoke(app, ["roadmap-drift", str(ecosystem), "--github"])

    assert result.exit_code == 1
    assert "--github needs --owner" in _output(result)


def test_roadmap_drift_never_writes_into_a_checkout(tmp_path: Path) -> None:
    checkouts = tmp_path / "checkouts"
    shutil.copytree(_DRIFT_FIXTURE / "checkouts", checkouts)
    roadmap = checkouts / "alpha-skill" / "ECOSYSTEM_ROADMAP.md"
    before = roadmap.read_bytes()

    result = runner.invoke(
        app,
        ["roadmap-drift", str(_DRIFT_FIXTURE / "ecosystem.json"), "--checkouts", str(checkouts)]
        + ["--out", str(roadmap)],
    )

    assert result.exit_code == 1
    assert "the audit never writes to a checkout" in _output(result)
    assert roadmap.read_bytes() == before


_FIELD_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "field_readiness"


def _field_args(*extra: str) -> list[str]:
    return [
        "diagnose",
        "--field",
        "--ownership-map",
        str(_FIELD_FIXTURE / "ecosystem.json"),
        "--checkouts",
        str(_FIELD_FIXTURE / "checkouts"),
        "--contracts",
        str(_FIELD_FIXTURE / "contracts"),
        *extra,
    ]


def test_diagnose_field_lists_every_skill_with_each_column_filled_or_unknown() -> None:
    result = runner.invoke(app, _field_args())

    assert result.exit_code == 0, _output(result)
    rows = [line for line in result.stdout.splitlines() if line.startswith("| ")][1:]
    assert [row.split(" | ")[0].lstrip("| ") for row in rows] == [
        "alpha-skill",
        "beta-skill",
        "delta-skill",
        "epsilon-skill",
        "gamma-skill",
    ]
    for row in rows:
        cells = [cell.strip() for cell in row.strip("|").split("|")][3:]
        assert len(cells) == 7
        assert set(cells) <= {"yes", "no", "unknown"}
    assert "| alpha-skill | read | read | yes | yes | yes | yes | no | unknown | yes |" in rows


def test_diagnose_field_json_and_out(tmp_path: Path) -> None:
    out = tmp_path / "report"

    printed = runner.invoke(app, _field_args("--json", "--out", str(out)))
    table = runner.invoke(app, _field_args("--out", str(out)))

    assert printed.exit_code == 0, _output(printed)
    written = (out / "field-readiness.json").read_bytes()
    assert written == printed.stdout.encode("utf-8")
    assert b"\r\n" not in written
    assert json.loads(printed.stdout)["skills"][0]["cells"]["hardware_encoder"]["value"] == "no"
    assert f"Report written to {out / 'field-readiness.json'}" in table.stdout


def test_diagnose_field_runs_under_read_only() -> None:
    result = runner.invoke(app, ["--read-only", *_field_args()])

    assert result.exit_code == 0, _output(result)


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--contract-file", "c.json"], "--contract-file cannot be used with it"),
        (["--contract-schema", "s.json"], "--contract-schema cannot be used with it"),
        (["--contract-timeout", "5"], "--contract-timeout cannot be used with it"),
        (["--github"], "exactly one of --checkouts DIR or --github"),
        (["--ownership-map", "second.json"], "exactly one --ownership-map"),
    ],
)
def test_diagnose_field_refuses_target_options(extra: list[str], message: str) -> None:
    result = runner.invoke(app, [*_field_args(), *extra])

    assert result.exit_code == 1
    assert message in _output(result)


def test_diagnose_field_takes_no_target(tmp_path: Path) -> None:
    result = runner.invoke(app, ["diagnose", str(tmp_path), *_field_args()[1:]])

    assert result.exit_code == 1
    assert "not a target" in _output(result)


def test_diagnose_field_never_writes_into_a_checkout(tmp_path: Path) -> None:
    checkouts = tmp_path / "checkouts"
    shutil.copytree(_FIELD_FIXTURE / "checkouts", checkouts)

    result = runner.invoke(
        app,
        ["diagnose", "--field", "--ownership-map", str(_FIELD_FIXTURE / "ecosystem.json")]
        + ["--checkouts", str(checkouts), "--out", str(checkouts / "alpha-skill")],
    )

    assert result.exit_code == 1
    assert "the audit never writes to a checkout" in _output(result)
    assert not (checkouts / "alpha-skill" / "field-readiness.json").exists()


def test_field_only_options_need_field(tmp_path: Path) -> None:
    result = runner.invoke(app, ["diagnose", str(tmp_path), "--checkouts", str(tmp_path), "--json"])

    assert result.exit_code == 1
    assert "--checkouts, --json only work with --field" in _output(result)


def test_diagnose_field_reports_an_unusable_contracts_directory(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        ["diagnose", "--field", "--ownership-map", str(_FIELD_FIXTURE / "ecosystem.json")]
        + ["--checkouts", str(_FIELD_FIXTURE / "checkouts"), "--contracts", str(tmp_path / "x")],
    )

    assert result.exit_code == 1
    assert "is not a directory" in _output(result)


def test_diagnose_field_reads_a_pinned_contract_by_its_identity(tmp_path: Path) -> None:
    contracts = tmp_path / "contracts" / "pins" / "beta"
    contracts.mkdir(parents=True)
    document = json.loads(
        (_FIELD_FIXTURE / "contracts" / "beta-skill.json").read_text(encoding="utf-8")
    )
    document["skill_id"] = "beta"
    (contracts / "contract_1.0.0.json").write_text(json.dumps(document), encoding="utf-8")

    result = runner.invoke(
        app,
        ["diagnose", "--field", "--ownership-map", str(_FIELD_FIXTURE / "ecosystem.json")]
        + ["--checkouts", str(_FIELD_FIXTURE / "checkouts"), "--json"]
        + ["--contracts", str(tmp_path / "contracts")],
    )

    assert result.exit_code == 0, _output(result)
    beta = next(row for row in json.loads(result.stdout)["skills"] if row["repo"] == "beta-skill")
    assert (beta["contract"], beta["contract_source"]) == ("read", "pins/beta/contract_1.0.0.json")
    assert beta["cells"]["alpha_output"]["value"] == "yes"


@pytest.mark.parametrize(
    ("skill_id", "contract"),
    [("beta", "read"), ("alpha", "missing"), (None, "missing")],
)
def test_diagnose_field_reads_a_nested_repo_named_file_only_by_its_identity(
    tmp_path: Path, skill_id: str | None, contract: str
) -> None:
    contracts = tmp_path / "contracts" / "pins"
    contracts.mkdir(parents=True)
    document = {} if skill_id is None else {"skill_id": skill_id}
    (contracts / "beta-skill.json").write_text(json.dumps(document), encoding="utf-8")

    result = runner.invoke(
        app,
        ["diagnose", "--field", "--ownership-map", str(_FIELD_FIXTURE / "ecosystem.json")]
        + ["--checkouts", str(_FIELD_FIXTURE / "checkouts"), "--json"]
        + ["--contracts", str(tmp_path / "contracts")],
    )

    assert result.exit_code == 0, _output(result)
    rows = {row["repo"]: row for row in json.loads(result.stdout)["skills"]}
    assert rows["beta-skill"]["contract"] == contract
    assert rows["alpha-skill"]["contract"] == "missing"


def test_diagnose_field_refuses_to_choose_between_a_nested_repo_named_file_and_another(
    tmp_path: Path,
) -> None:
    contracts = tmp_path / "contracts"
    (contracts / "pins").mkdir(parents=True)
    for label in ("pins/beta-skill.json", "contract_1.0.0.json"):
        (contracts / label).write_text('{"skill_id": "beta"}', encoding="utf-8")

    result = runner.invoke(
        app,
        ["diagnose", "--field", "--ownership-map", str(_FIELD_FIXTURE / "ecosystem.json")]
        + ["--checkouts", str(_FIELD_FIXTURE / "checkouts"), "--json"]
        + ["--contracts", str(contracts)],
    )

    beta = next(row for row in json.loads(result.stdout)["skills"] if row["repo"] == "beta-skill")
    assert beta["contract"] == "unavailable"
    assert "several contracts name this component" in beta["notes"][0]


def test_diagnose_field_refuses_to_choose_between_two_pinned_contracts(tmp_path: Path) -> None:
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    for version in ("1.0.0", "1.1.0"):
        (contracts / f"contract_{version}.json").write_text(
            '{"skill_id": "beta"}', encoding="utf-8"
        )

    result = runner.invoke(
        app,
        ["diagnose", "--field", "--ownership-map", str(_FIELD_FIXTURE / "ecosystem.json")]
        + ["--checkouts", str(_FIELD_FIXTURE / "checkouts"), "--json"]
        + ["--contracts", str(contracts)],
    )

    beta = next(row for row in json.loads(result.stdout)["skills"] if row["repo"] == "beta-skill")
    assert beta["contract"] == "unavailable"
    assert "several contracts name this component" in beta["notes"][0]


_SHAPE_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "contract_shape"


def _shape_args(*extra: str) -> list[str]:
    return [
        "contract-check",
        str(_SHAPE_FIXTURE / "ecosystem.json"),
        "--contracts",
        str(_SHAPE_FIXTURE / "contracts"),
        *extra,
    ]


def test_contract_check_fails_on_a_contract_that_breaks_the_schema() -> None:
    result = runner.invoke(app, _shape_args())

    assert result.exit_code == 1
    assert "Contract shape FAILED: 3 of 5 components have a saved contract" in result.stdout
    assert "| beta-skill | breaks | pins/beta/contract_1.0.0.json |" in result.stdout
    assert "/skill: expected object, got string" in result.stdout


def test_contract_check_passes_when_every_contract_matches(tmp_path: Path) -> None:
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    shutil.copy(_SHAPE_FIXTURE / "contracts" / "alpha-skill.json", contracts)

    result = runner.invoke(
        app,
        ["contract-check", str(_SHAPE_FIXTURE / "ecosystem.json"), "--contracts", str(contracts)],
    )

    assert result.exit_code == 0, _output(result)
    assert "Contract shape passed: 1 of 5 components" in result.stdout


def test_contract_check_reads_the_reference_schema_and_compares_the_bundled_copy(
    tmp_path: Path,
) -> None:
    from system_intelligence.integrations.ai_video_os import capability_contract_schema_bytes

    same = tmp_path / "same.schema.json"
    same.write_bytes(capability_contract_schema_bytes())
    changed = json.loads(capability_contract_schema_bytes())
    changed["properties"]["dependencies"]["items"]["required"] = ["version_range"]
    differs = tmp_path / "differs.schema.json"
    differs.write_text(json.dumps(changed), encoding="utf-8")

    with_same = runner.invoke(app, _shape_args("--contract-schema", str(same), "--json"))
    with_other = runner.invoke(app, _shape_args("--contract-schema", str(differs), "--json"))
    default = runner.invoke(app, _shape_args("--json"))

    assert json.loads(with_same.stdout)["bundled_copy"] == "same"
    assert json.loads(with_same.stdout)["schema_source"] == str(same)
    other = json.loads(with_other.stdout)
    assert other["bundled_copy"] == "differs"
    # The reference schema is the one applied: it no longer requires skill_id.
    beta = next(check for check in other["contracts"] if check["repo"] == "beta-skill")
    assert [item["pointer"] for item in beta["violations"]] == ["/skill"]
    assert json.loads(default.stdout)["bundled_copy"] == "this schema"
    assert (
        "differs from this one"
        in runner.invoke(app, _shape_args("--contract-schema", str(differs))).stdout
    )


def test_contract_check_baseline_json_and_out(tmp_path: Path) -> None:
    out = tmp_path / "report" / "contract-shape.json"
    args = _shape_args("--baseline", str(_SHAPE_FIXTURE / "baseline.json"), "--out", str(out))

    printed = runner.invoke(app, [*args, "--json"])
    table = runner.invoke(app, args)

    report = json.loads(printed.stdout)
    assert {row["repo"]: row["result"] for row in report["components"]}["beta-skill"] == "known"
    assert report["stale_baseline"][0]["pointer"] == "/provides"
    # epsilon-skill's file is not JSON, which no baseline accepts.
    assert printed.exit_code == 1
    assert out.read_bytes() == printed.stdout.encode("utf-8")
    assert f"Report written to {out}" in table.stdout


def test_contract_check_runs_under_read_only() -> None:
    result = runner.invoke(app, ["--read-only", *_shape_args()])

    assert "Contract shape FAILED" in result.stdout


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--baseline", "missing.json"], "--baseline missing.json"),
        (["--contract-schema", "missing.json"], "--contract-schema missing.json"),
    ],
)
def test_contract_check_reports_unusable_inputs(extra: list[str], message: str) -> None:
    result = runner.invoke(app, _shape_args(*extra))

    assert result.exit_code == 1
    assert message in _output(result)


def test_contract_check_refuses_a_bad_baseline(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    baseline.write_text('{"known_violations": [{"repo": "a"}]}', encoding="utf-8")

    result = runner.invoke(app, _shape_args("--baseline", str(baseline)))

    assert result.exit_code == 1
    assert "/known_violations/0/pointer: Field required" in _output(result)


def test_contract_check_never_writes_into_the_contracts_directory(tmp_path: Path) -> None:
    contracts = tmp_path / "contracts"
    shutil.copytree(_SHAPE_FIXTURE / "contracts", contracts)

    result = runner.invoke(
        app,
        ["contract-check", str(_SHAPE_FIXTURE / "ecosystem.json"), "--contracts", str(contracts)]
        + ["--out", str(contracts / "report.json")],
    )

    assert result.exit_code == 1
    assert "the check never writes there" in _output(result)
    assert not (contracts / "report.json").exists()


def test_contract_check_needs_a_contracts_directory(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "contract-check",
            str(_SHAPE_FIXTURE / "ecosystem.json"),
            "--contracts",
            str(tmp_path / "x"),
        ],
    )

    assert result.exit_code == 1
    assert "is not a directory" in _output(result)


@pytest.mark.parametrize("which", ["ecosystem", "schema", "baseline"])
def test_contract_check_never_overwrites_an_input(tmp_path: Path, which: str) -> None:
    from system_intelligence.integrations.ai_video_os import capability_contract_schema_bytes

    inputs = {
        "ecosystem": tmp_path / "ecosystem.json",
        "schema": tmp_path / "schema.json",
        "baseline": tmp_path / "baseline.json",
    }
    shutil.copy(_SHAPE_FIXTURE / "ecosystem.json", inputs["ecosystem"])
    inputs["schema"].write_bytes(capability_contract_schema_bytes())
    shutil.copy(_SHAPE_FIXTURE / "baseline.json", inputs["baseline"])
    before = inputs[which].read_bytes()

    result = runner.invoke(
        app,
        [
            "contract-check",
            str(inputs["ecosystem"]),
            "--contracts",
            str(_SHAPE_FIXTURE / "contracts"),
        ]
        + ["--contract-schema", str(inputs["schema"]), "--baseline", str(inputs["baseline"])]
        + ["--out", str(inputs[which])],
    )

    assert result.exit_code == 1
    assert "is one of the check's inputs" in _output(result)
    assert inputs[which].read_bytes() == before


_LAYER_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "layer_check"


def _layer_args(*extra: str) -> list[str]:
    return [
        "layer-check",
        str(_LAYER_FIXTURE / "ecosystem.json"),
        "--contracts",
        str(_LAYER_FIXTURE / "contracts"),
        "--layering",
        str(_LAYER_FIXTURE / "layering.json"),
        *extra,
    ]


def test_layer_check_fails_on_an_upward_or_same_layer_call() -> None:
    result = runner.invoke(app, _layer_args())

    assert result.exit_code == 1
    assert result.stdout.startswith("Layer check FAILED: 5 declared calls")
    assert "| beta-skill (skill) | gamma-skill (skill) | same | violation |" in result.stdout


def test_layer_check_report_only_exits_zero_and_still_says_failed(tmp_path: Path) -> None:
    out = tmp_path / "report" / "layers.json"

    printed = runner.invoke(app, _layer_args("--report-only", "--json", "--out", str(out)))
    table = runner.invoke(app, _layer_args("--report-only", "--out", str(out)))

    assert printed.exit_code == 0, _output(printed)
    report = json.loads(printed.stdout)
    assert report["passed"] is False and report["report_only"] is True
    assert out.read_bytes() == printed.stdout.encode("utf-8")
    assert "(report only: does not fail the run)" in table.stdout
    assert f"Report written to {out}" in table.stdout


def test_layer_check_passes_when_every_call_goes_down(tmp_path: Path) -> None:
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    shutil.copy(_LAYER_FIXTURE / "contracts" / "alpha-skill.json", contracts)
    ecosystem = json.loads((_LAYER_FIXTURE / "ecosystem.json").read_text(encoding="utf-8"))
    ecosystem["components"][4]["layer"] = "skill"
    eco = tmp_path / "ecosystem.json"
    eco.write_text(json.dumps(ecosystem), encoding="utf-8")

    result = runner.invoke(
        app,
        ["layer-check", str(eco), "--contracts", str(contracts)]
        + ["--layering", str(_LAYER_FIXTURE / "layering.json")],
    )

    assert result.exit_code == 0, _output(result)
    assert result.stdout.startswith("Layer check passed: 2 declared calls, 1 downward, 1 excepted")


def test_layer_check_runs_under_read_only() -> None:
    result = runner.invoke(app, ["--read-only", *_layer_args()])

    assert "Layer check FAILED" in result.stdout


def test_layer_check_refuses_a_bad_layering(tmp_path: Path) -> None:
    layering = tmp_path / "layering.json"
    layering.write_text('{"layers": ["a"], "exceptions": [{"from": "a"}]}', encoding="utf-8")
    missing = runner.invoke(app, [*_layer_args()[:4], "--layering", "missing.json"])

    result = runner.invoke(app, [*_layer_args()[:4], "--layering", str(layering)])

    assert result.exit_code == 1
    assert "/exceptions/0/to: Field required" in _output(result)
    assert missing.exit_code == 1
    assert "--layering missing.json" in _output(missing)


def test_layer_check_never_writes_into_its_inputs(tmp_path: Path) -> None:
    contracts = tmp_path / "contracts"
    shutil.copytree(_LAYER_FIXTURE / "contracts", contracts)
    layering = tmp_path / "layering.json"
    shutil.copy(_LAYER_FIXTURE / "layering.json", layering)
    base = ["layer-check", str(_LAYER_FIXTURE / "ecosystem.json"), "--contracts", str(contracts)]

    inside = runner.invoke(
        app, [*base, "--layering", str(layering), "--out", str(contracts / "r.json")]
    )
    onto = runner.invoke(app, [*base, "--layering", str(layering), "--out", str(layering)])
    no_dir = runner.invoke(
        app,
        ["layer-check", str(_LAYER_FIXTURE / "ecosystem.json"), "--contracts", str(tmp_path / "x")]
        + ["--layering", str(layering)],
    )

    assert inside.exit_code == 1 and "the check never writes there" in _output(inside)
    assert not (contracts / "r.json").exists()
    assert onto.exit_code == 1 and "one of the check's inputs" in _output(onto)
    assert layering.read_bytes() == (_LAYER_FIXTURE / "layering.json").read_bytes()
    assert no_dir.exit_code == 1 and "is not a directory" in _output(no_dir)


def _contract_files(tmp_path: Path, change: dict[str, object]) -> tuple[Path, Path]:
    base = {"skill_id": "alpha", "version": "0.3.0", "operations": ["inspect", "check"]}
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    old.write_text(json.dumps(base), encoding="utf-8")
    new.write_text(json.dumps({**base, **change}), encoding="utf-8")
    return old, new


def test_contract_diff_of_two_files_prints_the_verdict_and_the_bump(tmp_path: Path) -> None:
    old, new = _contract_files(tmp_path, {"operations": ["inspect", "check", "validate"]})

    result = runner.invoke(app, ["contract-diff", str(old), str(new)])

    assert result.exit_code == 0, _output(result)
    assert result.stdout.startswith(
        "Contract diff: additive; recommended bump: patch (0.3.0 -> 0.3.1)"
    )
    assert "| additive | `/operations/2` |" in result.stdout


def test_contract_diff_exits_zero_on_breaking_unless_asked(tmp_path: Path) -> None:
    old, new = _contract_files(tmp_path, {"operations": ["inspect"]})
    out = tmp_path / "report" / "diff.json"

    plain = runner.invoke(app, ["contract-diff", str(old), str(new), "--json", "--out", str(out)])
    failing = runner.invoke(app, ["contract-diff", str(old), str(new), "--fail-on-breaking"])

    assert plain.exit_code == 0, _output(plain)
    report = json.loads(plain.stdout)
    assert report["classification"] == "breaking" and report["recommended_bump"] == "minor"
    assert out.read_bytes() == plain.stdout.encode("utf-8")
    assert failing.exit_code == 1
    assert "Contract diff: breaking" in failing.stdout


def test_contract_diff_refuses_bad_arguments(tmp_path: Path) -> None:
    old, new = _contract_files(tmp_path, {})
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")

    one = runner.invoke(app, ["contract-diff", str(old)])
    both = runner.invoke(app, ["contract-diff", str(old), str(new), "--base-ref", "main"])
    head_only = runner.invoke(app, ["contract-diff", str(old), str(new), "--head-ref", "main"])
    not_json = runner.invoke(app, ["contract-diff", str(old), str(bad)])
    missing = runner.invoke(app, ["contract-diff", str(old), str(tmp_path / "none.json")])
    onto_input = runner.invoke(app, ["contract-diff", str(old), str(new), "--out", str(new)])
    no_repo = runner.invoke(
        app, ["contract-diff", "--base-ref", "main", "--repo", str(tmp_path / "nope")]
    )

    for result in (one, both, head_only, not_json, missing, onto_input, no_repo):
        assert result.exit_code == 1
    assert "give OLD NEW, or --base-ref" in _output(one)
    assert "not both" in _output(both)
    assert "--head-ref needs --base-ref" in _output(head_only)
    assert "not JSON" in _output(not_json)
    assert "is one of the inputs" in _output(onto_input)
    assert "is not a directory" in _output(no_repo)
    assert json.loads(new.read_text(encoding="utf-8"))["skill_id"] == "alpha"


def _git_repo(tmp_path: Path) -> Path:
    if shutil.which("git") is None:  # pragma: no cover
        pytest.skip("git is not installed")
    repo = tmp_path / "repo"
    (repo / "contract").mkdir(parents=True)
    contract = repo / "contract" / "contract.json"
    contract.write_text(json.dumps({"version": "1.2.0", "ops": ["a", "b"]}), encoding="utf-8")

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
            cwd=repo,
            check=True,
            capture_output=True,
        )

    git("init", "-q", "-b", "main")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "head")
    contract.write_text(json.dumps({"version": "1.2.0", "ops": ["a"]}), encoding="utf-8")
    git("commit", "-q", "-am", "remove b")
    contract.write_text(json.dumps({"version": "1.2.0", "ops": ["a", "c"]}), encoding="utf-8")
    return repo


def test_contract_diff_between_two_refs_and_against_the_working_tree(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)

    refs = runner.invoke(
        app,
        ["contract-diff", "--repo", str(repo), "--base-ref", "main", "--head-ref", "head"]
        + ["--json"],
    )
    working = runner.invoke(app, ["contract-diff", "--repo", str(repo), "--base-ref", "head"])

    assert refs.exit_code == 0, _output(refs)
    report = json.loads(refs.stdout)
    assert report["classification"] == "breaking" and report["recommended_bump"] == "major"
    assert report["old_source"] == "main:contract/contract.json"
    assert report["new_source"] == "head:contract/contract.json"
    assert working.exit_code == 0, _output(working)
    assert working.stdout.startswith("Contract diff: additive; recommended bump: minor")


def test_contract_diff_with_no_contract_on_either_side_is_an_error(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)

    result = runner.invoke(
        app,
        ["contract-diff", "--repo", str(repo), "--base-ref", "main", "--path", "other.json"]
        + ["--head-ref", "head"],
    )
    bad_ref = runner.invoke(app, ["contract-diff", "--repo", str(repo), "--base-ref", "nope"])

    assert result.exit_code == 1
    assert "neither side has a contract" in _output(result)
    assert bad_ref.exit_code == 1 and "is not a commit" in _output(bad_ref)


def test_contract_diff_runs_under_read_only(tmp_path: Path) -> None:
    old, new = _contract_files(tmp_path, {})

    result = runner.invoke(app, ["--read-only", "contract-diff", str(old), str(new)])

    assert result.exit_code == 0, _output(result)
    assert result.stdout.startswith("Contract diff: none; recommended bump: none")


def test_contract_diff_reads_a_leading_slash_path_from_the_repository(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)

    result = runner.invoke(
        app,
        ["contract-diff", "--repo", str(repo), "--base-ref", "head"]
        + ["--path", "/contract/contract.json", "--json"],
    )

    assert result.exit_code == 0, _output(result)
    report = json.loads(result.stdout)
    assert report["classification"] == "additive"
    assert report["new_source"] == "working tree:contract/contract.json"
