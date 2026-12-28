"""Gate B manifest of paper 1: only a locked SAP on develop gives one."""

from __future__ import annotations

import json

import pytest

from scripts import paper1_gate_b
from software.data_io import paper1_guard
from software.data_io.paper1_guard import (
    LockManifestError,
    build_gate_b_manifest,
    sap_lock_problems,
    verify_gate_b_manifest,
)
from tests.paper1_lock_fixture import CONFIG_PATH, SAP_PATH, LockedRepo

DRAFT = "> **Trạng thái: bản 2026-12-24, chưa khóa.** Khóa bằng một commit.\n"
STATUS = "> **Trạng thái: khóa 2026-12-26, đăng ký 2026-12-27.**\n"
FOOT = "\n**Foot v1 cho bài 1: duyệt 2026-12-25.**\n"
DEVELOP = "refs/remotes/origin/develop"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    locked = LockedRepo(tmp_path)
    locked.write(SAP_PATH, f"# SAP\n\n{STATUS}{FOOT}")
    locked.commit("lock")
    locked.git("update-ref", DEVELOP, "HEAD")
    monkeypatch.setattr(paper1_guard, "_repo_root", lambda: locked.repo)
    monkeypatch.setattr(paper1_gate_b, "REPO", locked.repo)
    return locked


def build(repo, output, commit=None):
    commit = commit or repo.head()
    return paper1_gate_b.main(
        ["build", "--sap-commit", commit, "--output", str(output)]
    )


def test_what_a_sap_needs_before_the_lock():
    assert sap_lock_problems(STATUS + FOOT) == []
    assert len(sap_lock_problems(DRAFT + FOOT)) == 1
    assert len(sap_lock_problems(STATUS)) == 1
    assert len(sap_lock_problems("# no status line")) == 2
    # Two status lines could say two things.
    assert len(sap_lock_problems(STATUS + STATUS + FOOT)) == 1
    # The rule of section 5 speaks of the approval without giving its day.
    assert len(sap_lock_problems(STATUS + "Foot v1 cho bài 1: duyệt ở Cổng B")) == 1


def test_the_manifest_passes_the_check_of_the_guard(repo, capsys):
    output = repo.outside / "gate_b.json"
    assert build(repo, output) == 0
    raw = output.read_bytes()
    content = json.loads(raw)
    assert b"\r" not in raw
    assert content["osf_registration"] is None
    assert content["sap_commit"] == repo.head()
    assert content["sap_sha256"] == repo.sha(SAP_PATH)
    assert content["config_sha256"] == repo.sha(CONFIG_PATH)

    sha256 = paper1_guard.sha256_bytes_file(output)
    assert sha256 in capsys.readouterr().out
    verify_gate_b_manifest(output, expected_manifest_sha256=sha256)
    args = ["verify", "--gate-b-manifest", str(output), "--gate-b-sha256"]
    assert paper1_gate_b.main([*args, sha256]) == 0
    with pytest.raises(LockManifestError):
        paper1_gate_b.main([*args, "0" * 64])


def test_a_commit_that_is_not_on_develop_is_refused(repo):
    repo.write("notes.txt", "later\n")
    ahead = repo.commit("not merged")
    with pytest.raises(LockManifestError, match="not on origin/develop"):
        build(repo, repo.outside / "ahead.json", ahead)
    with pytest.raises(LockManifestError, match="full 40-char"):
        build(repo, repo.outside / "short.json", ahead[:12])
    assert not (repo.outside / "ahead.json").exists()


def test_a_sap_that_is_still_a_draft_is_refused(repo, capsys):
    repo.write(SAP_PATH, f"# SAP\n\n{DRAFT}")
    draft = repo.commit("draft")
    repo.git("update-ref", DEVELOP, "HEAD")
    with pytest.raises(LockManifestError, match="status line.*foot v1"):
        build(repo, repo.outside / "draft.json", draft)
    assert paper1_gate_b.main(["check"]) == 1
    assert capsys.readouterr().out.count("Still open:") == 2


def test_nothing_is_written_when_the_config_is_not_what_the_code_runs(repo, capsys):
    assert paper1_gate_b.main(["check"]) == 0
    config = json.loads((repo.repo / CONFIG_PATH).read_text(encoding="utf-8"))
    config["seeds"]["outer"] += 1
    repo.write(CONFIG_PATH, json.dumps(config))
    changed = repo.commit("another seed")
    repo.git("update-ref", DEVELOP, "HEAD")
    output = repo.outside / "config.json"
    with pytest.raises(LockManifestError):
        build(repo, output, changed)
    assert not output.exists()
    assert paper1_gate_b.main(["check"]) == 1


def test_a_file_edited_after_the_lock_commit_is_refused(repo):
    commit = repo.head()
    repo.write(SAP_PATH, f"# SAP, edited\n\n{STATUS}{FOOT}")
    output = repo.outside / "edited.json"
    with pytest.raises(LockManifestError, match="SAP file SHA-256 differs"):
        build(repo, output, commit)
    assert not output.exists()


def test_the_manifest_never_goes_into_git_or_over_a_file(repo):
    inside = repo.repo / "gate_b.json"
    existing = repo.outside / "old.json"
    existing.write_text("{}", encoding="utf-8")
    for output in (inside, existing):
        with pytest.raises(SystemExit):
            build(repo, output)
    assert build_gate_b_manifest(
        repo.head(), sap_path=SAP_PATH, config_path=CONFIG_PATH
    )
    assert existing.read_text(encoding="utf-8") == "{}"
