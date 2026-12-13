"""The optional `built` and `accepted` statuses: CLI, sprint progress, archiving, board columns."""

from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from agile_backlog.cli import main
from agile_backlog.models import STATUSES, BacklogItem
from agile_backlog.pure import (
    board_statuses,
    group_done_by_sprint,
    group_items_by_section,
    is_recent_sprint,
    is_recently_done,
)
from agile_backlog.styles import COLUMN_STYLES, LABELS


def _item(**overrides) -> BacklogItem:
    return BacklogItem(**(dict(id="test", title="Test", priority="P2", category="feature") | overrides))


@pytest.fixture
def run(tmp_path: Path):
    def _run(*args: str):
        return CliRunner().invoke(main, ["--backlog-dir", str(tmp_path), *args])

    return _run


@pytest.mark.parametrize("status", ["built", "accepted"])
def test_cli_moves_lists_shows_and_notes(run, tmp_path: Path, status: str):
    run("add", "Task A", "--category", "feature", "--sprint", "5")
    assert run("move", "task-a", "--status", status).exit_code == 0
    assert yaml.safe_load((tmp_path / "task-a.yaml").read_text())["status"] == status

    assert "task-a" in run("list", "--status", status).output
    assert "Skipped" not in run("list").output
    assert f"Status:      {status}" in run("show", "task-a").output
    assert run("note", "task-a", "still owes a review").exit_code == 0
    assert yaml.safe_load((tmp_path / "task-a.yaml").read_text())["status"] == status


def test_unknown_status_is_still_refused(run):
    run("add", "Task A", "--category", "feature")
    assert run("move", "task-a", "--status", "shipped").exit_code == 2


def test_sprint_status_groups_each_finished_status_and_counts_all_complete(run):
    for name, status in [("a", "built"), ("b", "accepted"), ("c", "done"), ("d", "doing")]:
        run("add", f"Task {name}", "--category", "feature", "--sprint", "5")
        run("move", f"task-{name}", "--status", "doing", "--phase", "review")
        run("move", f"task-{name}", "--status", status)
    out = run("sprint-status", "--sprint", "5").output
    assert "review (1):" in out
    for group in ("built (1):", "accepted (1):", "done (1):"):
        assert group in out
    assert out.count("task-a") == 1
    assert "Progress: 3/4 complete" in out


def test_built_stays_visible_and_accepted_is_archived_like_done():
    old = date.today() - timedelta(days=30)
    assert is_recent_sprint(_item(status="built", sprint_target=1), current_sprint=9)
    assert is_recently_done(_item(status="built", updated=old))
    assert not is_recent_sprint(_item(status="accepted", sprint_target=1), current_sprint=9)
    assert not is_recently_done(_item(status="accepted", updated=old))


def test_done_view_holds_accepted_but_not_built():
    items = [_item(id=s, status=s, sprint_target=5) for s in STATUSES]
    assert {i.id for i in group_done_by_sprint(items)[5]} == {"accepted", "done"}


def test_planning_sections_hold_only_backlog_items():
    items = [_item(id=s, status=s) for s in STATUSES]
    assert [i.id for i in group_items_by_section(items, 5)["backlog"]] == ["backlog"]


def test_board_shows_optional_columns_only_when_used():
    assert board_statuses([_item(status="doing")]) == ["backlog", "doing", "done"]
    assert board_statuses([_item(status="built")]) == ["backlog", "doing", "built", "done"]
    assert board_statuses([_item(id=s, status=s) for s in STATUSES]) == STATUSES


def test_every_status_has_a_label_and_a_column_style():
    assert set(LABELS) == set(COLUMN_STYLES) == set(STATUSES)


def test_schema_lists_the_same_statuses():
    import agile_backlog

    schema = (Path(agile_backlog.__file__).parent / "schema.yaml").read_text()
    assert f"enum: [{', '.join(STATUSES)}]" in schema
