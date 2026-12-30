"""Findings are resolved on Azure DevOps and GitLab when the head of the PR moved."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pr_agent.algo.comment_identity import PRReviewHeader
from pr_agent.algo.review_finding_state import (
    parse_review_state,
    reconcile_review_findings,
    serialize_review_state,
)
from pr_agent.config_loader import get_settings
from pr_agent.git_providers.azuredevops_provider import AzureDevopsProvider
from pr_agent.git_providers.gitlab_provider import GitLabProvider
from pr_agent.tools.pr_reviewer import PRReviewer

OLD, NEW = "a" * 40, "b" * 40


@pytest.fixture(autouse=True)
def design_bench_settings():
    settings = get_settings()
    wanted = {
        "config.publish_output": True,
        "config.is_auto_command": False,
        "pr_reviewer.persistent_comment": True,
        "pr_reviewer.persistent_finding_state": True,
        "pr_reviewer.inline_key_issues": False,
        "gitlab.url": "https://gitlab.example.com",
        "gitlab.personal_access_token": "token",
    }
    before = {key: settings.get(key, None) for key in wanted}
    for key, value in wanted.items():
        settings.set(key, value)
    yield
    for key, value in before.items():
        settings.set(key, value)


def _azure(monkeypatch, head):
    # The API returns None for these fields while the merge is not computed yet.
    commit = SimpleNamespace(commit_id=head) if head else None
    client = MagicMock()
    client.get_pull_request_by_id.return_value = SimpleNamespace(
        title="t", description="", source_ref_name="refs/heads/f", target_ref_name="refs/heads/main",
        last_merge_commit=SimpleNamespace(commit_id=head) if head else None,
        last_merge_source_commit=commit, last_merge_target_commit=SimpleNamespace(commit_id="c" * 40),
    )
    client.get_pull_request_commits.return_value = [SimpleNamespace(commit_id=head)] if head else []
    monkeypatch.setattr(AzureDevopsProvider, "_get_azure_devops_client", staticmethod(lambda: (client, None)))
    return AzureDevopsProvider("https://dev.azure.com/org/project/_git/repo/pullrequest/1")


def _gitlab(monkeypatch, head):
    refs = {"base_sha": "c" * 40, "start_sha": "c" * 40, "head_sha": head} if head else None
    merge_request = SimpleNamespace(
        title="t", description="", iid=1, web_url="https://gitlab.example.com/g/r/-/merge_requests/1",
        source_branch="f", target_branch="main", sha=head, diff_refs=refs,
        diffs=SimpleNamespace(list=lambda **_: [SimpleNamespace(id=1, head_commit_sha=head)]),
        commits=lambda **_: [SimpleNamespace(id=head, web_url="u")] if head else [],
    )
    project = SimpleNamespace(id=1, mergerequests=SimpleNamespace(get=lambda *_, **__: merge_request))
    client = SimpleNamespace(projects=SimpleNamespace(get=lambda *_, **__: project))
    monkeypatch.setattr("pr_agent.git_providers.gitlab_provider.gitlab.Gitlab", lambda **_: client)
    return GitLabProvider("https://gitlab.example.com/g/r/-/merge_requests/1")


PROVIDERS = pytest.mark.parametrize("make_provider", [_azure, _gitlab], ids=["azure", "gitlab"])


def _review(provider, previous_head):
    """Run a full review without findings after one with a finding; return the stored state."""
    finding = {"body": "The lock is never released.", "path": "app.py", "line_start": 2, "line_end": 2}
    previous = reconcile_review_findings(
        None, [finding], allow_resolution=True, head_sha=previous_head, timestamp="2026-01-01T00:00:00Z"
    ).state
    body = f"{PRReviewHeader.REGULAR.value} 🔍\n\nold review\n\n{serialize_review_state(previous)}"
    comment = SimpleNamespace(body=body, id=1)
    provider.get_issue_comments = lambda: [comment]
    provider.get_issue_comments_newest_first = lambda: [comment]
    provider.is_comment_authored_by_pr_agent = lambda *_: True
    provider.supports_review_finding_state = lambda: True
    provider.is_supported = lambda capability: capability in ("get_issue_comments", "gfm_markdown")
    provider.get_diff_files = lambda: []

    reviewer = PRReviewer.__new__(PRReviewer)
    reviewer.git_provider = provider
    reviewer.pr_url = provider.pr_url
    reviewer.incremental = SimpleNamespace(is_incremental=False)
    reviewer.remaining_files_list = []
    reviewer.set_review_labels = MagicMock()
    reviewer._review_state_block_reason = None
    reviewer.prediction = "review:\n  key_issues_to_review: []\n"
    parsed = parse_review_state(reviewer._prepare_pr_review())
    assert parsed.valid and parsed.present
    return parsed.state


@PROVIDERS
def test_finding_is_resolved_after_the_head_moved(monkeypatch, make_provider):
    state = _review(make_provider(monkeypatch, NEW), OLD)
    assert state["last_run"]["head_sha"] == NEW
    assert [f["state"] for f in state["findings"]] == ["RESOLVED"]


@PROVIDERS
def test_finding_stays_active_on_the_same_head(monkeypatch, make_provider):
    state = _review(make_provider(monkeypatch, NEW), NEW)
    assert state["last_run"]["head_sha"] == NEW
    assert [f["state"] for f in state["findings"]] == ["ACTIVE"]


@PROVIDERS
def test_unknown_head_resolves_nothing(monkeypatch, make_provider):
    state = _review(make_provider(monkeypatch, None), OLD)
    assert state["last_run"]["head_sha"] == ""
    assert [f["state"] for f in state["findings"]] == ["ACTIVE"]


@pytest.mark.parametrize("value", [NEW, SimpleNamespace(sha=NEW), SimpleNamespace(id=NEW)])
def test_providers_with_a_last_commit_still_work(monkeypatch, value):
    from pr_agent.git_providers.github_provider import GithubProvider

    provider = GithubProvider.__new__(GithubProvider)
    provider.pr = SimpleNamespace(head=SimpleNamespace(sha=NEW), title="t", html_url="https://github.com/o/r/pull/1")
    provider.pr_url = "https://github.com/o/r/pull/1"
    provider.last_commit_id = value if not isinstance(value, str) else SimpleNamespace(sha=value)
    provider.get_latest_commit_url = lambda: "u"
    state = _review(provider, OLD)
    assert state["last_run"]["head_sha"] == NEW
    assert [f["state"] for f in state["findings"]] == ["RESOLVED"]
