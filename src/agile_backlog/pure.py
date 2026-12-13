"""Pure functions for agile-backlog — framework-independent, fully tested."""

import html as _html
import re as _re
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

from agile_backlog.config import get_current_sprint
from agile_backlog.models import CLOSED_STATUSES, OPTIONAL_STATUSES, STATUSES, BacklogItem
from agile_backlog.tokens import CATEGORY_STYLES, PRIORITY_COLORS, PRIORITY_ORDER


def safe_html(text: str) -> str:
    """Escape user content for safe embedding in HTML. Use this for ALL user-provided text."""
    return _html.escape(text)


# Tool -> category mapping for the Context view "Categories" tab. Tools not present
# here are intentionally not bucketed (see categorize_tools).
TOOL_CATEGORIES: dict[str, str] = {
    "Read": "Reads",
    "Glob": "Reads",
    "Edit": "Writes",
    "Write": "Writes",
    "Grep": "Search",
    "Bash": "Execution",
}
_CATEGORY_ORDER = ("Reads", "Writes", "Search", "Execution")


def categorize_tools(by_tool: dict[str, int], tool_tokens: dict[str, int]) -> dict[str, dict]:
    """Group per-tool call counts and token costs into the four fixed categories.

    Returns exactly four rows (Reads, Writes, Search, Execution), each ``{calls, tokens, pct}``
    where ``pct`` is the category's share of total categorized tokens. Tools absent from
    ``TOOL_CATEGORIES`` (e.g. Agent, Skill) are ignored rather than bucketed.
    """
    rows: dict[str, dict] = {cat: {"calls": 0, "tokens": 0, "pct": 0.0} for cat in _CATEGORY_ORDER}
    for tool, category in TOOL_CATEGORIES.items():
        rows[category]["calls"] += by_tool.get(tool, 0)
        rows[category]["tokens"] += tool_tokens.get(tool, 0)
    total_tokens = sum(r["tokens"] for r in rows.values())
    if total_tokens > 0:
        for r in rows.values():
            r["pct"] = round(r["tokens"] / total_tokens * 100, 1)
    return rows


def compute_reread_waste(entries: list[dict], threshold: int = 3) -> list[dict]:
    """Per-file re-read waste: files read more than ``threshold`` times.

    Returns ``[{file, count, reread_tokens}]`` sorted by count desc, where ``reread_tokens``
    counts the wasted tokens of the redundant re-reads ((count - 1) re-reads * per-read tokens).
    Per-read tokens reuse context_report's TOKENS_PER_LINE/DEFAULT_FULL_FILE_LINES semantics.
    """
    from agile_backlog.context_report import DEFAULT_FULL_FILE_LINES, TOKENS_PER_LINE

    read_entries = [e for e in entries if e.get("tool", "Read") == "Read" and e.get("file")]
    counts: dict[str, int] = {}
    lines_sum: dict[str, int] = {}
    for e in read_entries:
        f = e["file"]
        counts[f] = counts.get(f, 0) + 1
        lines = e.get("lines") or e.get("limit") or DEFAULT_FULL_FILE_LINES
        lines_sum[f] = lines_sum.get(f, 0) + lines

    result: list[dict] = []
    for f, count in counts.items():
        if count <= threshold:
            continue
        avg_lines = lines_sum[f] / count
        reread_tokens = int((count - 1) * avg_lines * TOKENS_PER_LINE)
        result.append({"file": f, "count": count, "reread_tokens": reread_tokens})
    result.sort(key=lambda r: -r["count"])
    return result


def category_style(category: str) -> tuple[str, str]:
    """Return (text_color, bg_color) for a category."""
    return CATEGORY_STYLES.get(category, ("#9ca3af", "rgba(156,163,175,0.10)"))


def filter_items(
    items: list[BacklogItem],
    status: str | None = None,
    priority: str | None = None,
    category: str | None = None,
    sprint: int | None = None,
    search: str = "",
) -> list[BacklogItem]:
    """Apply filters to items. Multiple filters combine with AND logic.

    Priority supports ranges: "P1" (exact), "P2+" (P1 and P2), "P3+" (all).
    """
    result = items
    if status:
        result = [i for i in result if i.status == status]
    if priority:
        if priority.endswith("+"):
            max_level = PRIORITY_ORDER.get(priority[:-1], 3)
            result = [i for i in result if PRIORITY_ORDER.get(i.priority, 99) <= max_level]
        else:
            result = [i for i in result if i.priority == priority]
    if category:
        result = [i for i in result if i.category == category]
    if sprint is not None:
        result = [i for i in result if i.sprint_target == sprint]
    if search:
        q = search.lower()
        result = [
            i
            for i in result
            if q in i.title.lower() or q in i.description.lower() or any(q in t.lower() for t in i.tags)
        ]
    return result


def render_card_html(item: BacklogItem) -> str:
    """Render a unified two-line card row as HTML. Used by both board and backlog views."""
    pri_color = PRIORITY_COLORS.get(item.priority, ("#6b7280", "rgba(107,114,128,0.08)"))
    bar_color = pri_color[0]
    cat_style = category_style(item.category)
    title_color = "#71717a" if item.priority in ("P3", "P4") else "#e4e4e7"

    badge = comment_badge_html(item.comments)
    esc_cat = _html.escape(item.category)
    cat_pill = (
        f'<span style="font-size:9px;color:{cat_style[0]};background:{cat_style[1]};'
        f'padding:1px 6px;border-radius:3px;">{esc_cat}</span>'
    )
    esc_pri = _html.escape(item.priority)
    pri_pill = (
        f'<span style="font-size:9px;color:{pri_color[0]};background:{pri_color[1]};'
        f'padding:1px 6px;border-radius:3px;font-weight:600;">{esc_pri}</span>'
    )
    complexity = _complexity_badge(item.complexity) if item.complexity else ""
    sprint_pill = _sprint_badge(item.sprint_target) if item.sprint_target else ""

    tag_chips = "".join(
        f'<span style="font-size:9px;color:#52525b;background:rgba(82,82,91,0.10);'
        f'padding:1px 6px;border-radius:3px;margin-right:4px;">{_html.escape(t)}</span>'
        for t in item.tags
    )

    ts = relative_time(item.updated)

    return (
        f'<div style="border-left:2px solid {bar_color};padding:6px 10px;cursor:pointer;'
        f'border-radius:5px;margin:1px 0;" class="mc-card-row">'
        f'<div style="display:flex;align-items:center;gap:8px;">'
        f'<span style="color:{title_color};font-size:12.5px;font-weight:500;'
        f'flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{_html.escape(item.title)}</span>'
        f'<span style="display:flex;gap:5px;align-items:center;flex-shrink:0;">'
        f"{badge}{cat_pill}{pri_pill}</span>"
        f"</div>"
        f'<div style="display:flex;align-items:center;gap:5px;margin-top:3px;">'
        f"{sprint_pill}{complexity}{tag_chips}"
        f'<span style="font-size:9px;color:#a1a1aa;margin-left:auto;">{ts}</span>'
        f"</div>"
        f"</div>"
    )


def detect_current_sprint(items: list[BacklogItem]) -> int | None:
    """Return the current sprint number. Checks config first, infers from doing items second."""
    configured = get_current_sprint()
    if configured is not None:
        return configured
    sprints = [i.sprint_target for i in items if i.status == "doing" and i.sprint_target]
    return max(sprints) if sprints else None


def _complexity_badge(complexity: str) -> str:
    """Return an HTML badge for complexity (S/M/L)."""
    colors = {"S": ("#065f46", "#d1fae5"), "M": ("#92400e", "#fef3c7"), "L": ("#dc2626", "#fef2f2")}
    text_color, bg_color = colors.get(complexity, ("#4b5563", "#f3f4f6"))
    return (
        f'<span style="display:inline-flex;align-items:center;height:20px;'
        f"font-size:11px;font-weight:600;text-transform:uppercase;"
        f"color:{text_color};background:{bg_color};"
        f'padding:2px 8px;border-radius:4px;">{complexity}</span>'
    )


def _sprint_badge(sprint: int) -> str:
    """Return an HTML badge for the sprint number (e.g. S23)."""
    return (
        f'<span style="display:inline-flex;align-items:center;height:20px;'
        f"font-size:9px;font-weight:600;text-transform:uppercase;letter-spacing:0.03em;"
        f"color:#0e7490;background:rgba(6,182,212,0.12);"
        f'padding:1px 5px;border-radius:3px;white-space:nowrap;">S{sprint}</span>'
    )


def comment_badge_html(comments: list[dict]) -> str:
    """Return HTML for the comment badge on a card."""
    if not comments:
        return ""
    flagged_count = sum(1 for n in comments if n.get("flagged") and not n.get("resolved"))
    total_count = len(comments)
    _badge = "border-radius:9999px;padding:1px 7px;font-size:11px;margin-left:6px;color:#fff;"
    if flagged_count > 0:
        # Red badge for unresolved flagged
        return f'<span style="background:#f87171;{_badge}">{flagged_count}</span>'
    elif total_count > 0:
        # Blue badge for total comments (no unresolved flagged)
        return f'<span style="background:#3b82f6;{_badge}">{total_count}</span>'
    return ""


def board_statuses(items: list[BacklogItem]) -> list[str]:
    """Board columns in order. An optional status gets a column only when an item uses it."""
    used = {i.status for i in items}
    return [s for s in STATUSES if s not in OPTIONAL_STATUSES or s in used]


def group_items_by_section(items: list[BacklogItem], current_sprint: int | None) -> dict[str, list[BacklogItem]]:
    """Group backlog/unplanned items into three planning sections.

    Items past 'backlog' are excluded (they belong on the board).
    """
    backlog, vnext, vfuture = [], [], []
    for item in items:
        if item.status != "backlog":
            continue
        if current_sprint is None or item.sprint_target is None:
            backlog.append(item)
        elif item.sprint_target == current_sprint + 1:
            vnext.append(item)
        elif item.sprint_target >= current_sprint + 2:
            vfuture.append(item)
        else:
            backlog.append(item)

    def _sort_key(i: BacklogItem) -> tuple:
        return (PRIORITY_ORDER.get(i.priority, 99), str(i.updated))

    backlog.sort(key=_sort_key)
    vnext.sort(key=_sort_key)
    vfuture.sort(key=_sort_key)
    return {"backlog": backlog, "vnext": vnext, "vfuture": vfuture}


# Planning-view lane sizing (backlog/vnext/vfuture). Every lane's flex-grow weight is
# clamped into this range: MIN keeps an empty lane from disappearing (it still needs room
# for its header + "No items." line), MAX stops a single huge lane from starving the others
# down to nothing when counts are wildly lopsided (e.g. 500 vs 1 vs 1).
LANE_MIN_WEIGHT = 1.0
LANE_MAX_WEIGHT = 12.0
# When a lane is zoomed, its weight is boosted to at least this multiple of the combined
# weight of the other lanes, guaranteeing it a majority (>50%) share of the vertical space
# while the other lanes keep whatever weight their own contents earned — they stay visible
# and scrollable rather than collapsing to a bare header.
LANE_ZOOM_MAJORITY_RATIO = 1.5


def lane_flex_weights(counts: Sequence[int], focus_index: int | None = None) -> list[float]:
    """Compute proportional flex-grow weights for planning lanes from their item counts.

    Weight scales with item count so a full lane claims more vertical space than a
    near-empty one, clamped to [LANE_MIN_WEIGHT, LANE_MAX_WEIGHT] so a huge lane can't
    erase a small one and an empty lane still gets a readable floor. When ``focus_index``
    is given (zoom mode), that lane's weight is boosted to a majority share while the
    other lanes keep their normal weights instead of collapsing to zero.
    """
    if not counts:
        return []
    weights = [min(max(float(count), LANE_MIN_WEIGHT), LANE_MAX_WEIGHT) for count in counts]
    if focus_index is not None:
        others_total = sum(w for i, w in enumerate(weights) if i != focus_index)
        weights[focus_index] = max(weights[focus_index], others_total * LANE_ZOOM_MAJORITY_RATIO, LANE_MIN_WEIGHT)
    return weights


_COMPLEXITY_SIZES = ("S", "M", "L")


def summarize_complexity(items: list[BacklogItem]) -> dict[str, int]:
    """Summarize a lane's items by complexity: per-size counts plus an 'unsized' count.

    Items with complexity=None are counted as 'unsized' rather than dropped — an item
    invisible to any total is exactly the failure mode this exists to surface.
    """
    breakdown = dict.fromkeys(_COMPLEXITY_SIZES, 0)
    breakdown["unsized"] = 0
    for item in items:
        if item.complexity is None:
            breakdown["unsized"] += 1
        else:
            breakdown[item.complexity] += 1
    return breakdown


def format_complexity_breakdown(breakdown: dict[str, int]) -> str:
    """Render a complexity breakdown as compact text, e.g. '2L 1S' or '2L 1S, 1 unsized'.

    Sizes with a zero count are omitted. Returns '' when the whole breakdown is zero, so
    callers can skip rendering a misleading breakdown next to an empty lane.
    """
    parts = [f"{breakdown[size]}{size}" for size in ("L", "M", "S") if breakdown.get(size)]
    text = " ".join(parts)
    unsized = breakdown.get("unsized", 0)
    if unsized:
        text = f"{text}, {unsized} unsized" if text else f"{unsized} unsized"
    return text


def group_done_by_sprint(items: list[BacklogItem]) -> dict[int | None, list[BacklogItem]]:
    groups: dict[int | None, list[BacklogItem]] = {}
    for item in items:
        if item.status not in CLOSED_STATUSES:
            continue
        groups.setdefault(item.sprint_target, []).append(item)

    def _sort_key(i: BacklogItem) -> int:
        return PRIORITY_ORDER.get(i.priority, 99)

    for v in groups.values():
        v.sort(key=_sort_key)

    # Return ordered: numeric sprints descending, then None
    ordered: dict[int | None, list[BacklogItem]] = {}
    numeric_keys = sorted((k for k in groups if k is not None), reverse=True)
    for k in numeric_keys:
        ordered[k] = groups[k]
    if None in groups:
        ordered[None] = groups[None]
    return ordered


def parse_sprint_handover(handover_dir: str | Path, sprint_num: int) -> dict[str, str] | None:
    path = Path(handover_dir) / f"SPRINT{sprint_num}_HANDOVER.md"
    if not path.exists():
        return None
    import re

    text = path.read_text()
    result: dict[str, str] = {}
    # Title line: "# Sprint N Handover — Theme"
    m = re.search(r"^# Sprint \d+ Handover\s*[—–-]\s*(.+)$", text, re.MULTILINE)
    if m:
        result["theme"] = m.group(1).strip()
    # Date
    m = re.search(r"^\*\*Date:\*\*\s*(.+)$", text, re.MULTILINE)
    if m:
        result["date"] = m.group(1).strip()
    # Tests
    m = re.search(r"^\*\*Tests:\*\*\s*(.+)$", text, re.MULTILINE)
    if m:
        result["tests"] = m.group(1).strip()
    # Commits
    m = re.search(r"^\*\*Commits:\*\*\s*(.+)$", text, re.MULTILINE)
    if m:
        result["commits"] = m.group(1).strip()
    # Completed Tasks
    m = re.search(r"## Completed Tasks \((\d+/\d+)\)", text)
    if m:
        result["completed"] = m.group(1)
    return result if result else None


def apply_reopen(item: BacklogItem, reason: str) -> None:
    """Apply reopen logic to a done item: add reason note, set status=doing, phase=build."""
    item.notes = f"{item.notes}\n\n[Reopened {date.today().isoformat()}] {reason}".strip()
    item.status = "doing"
    item.phase = "build"
    item.updated = date.today()


def render_comment_html(comment: dict) -> str:
    """Render a single comment as an iMessage-style chat bubble."""
    author = comment.get("author", "agent")
    text = comment.get("text", "")
    created = comment.get("created", "")
    flagged = comment.get("flagged", False)
    resolved = comment.get("resolved", False)

    is_user = author == "user"
    align = "flex-end" if is_user else "flex-start"
    icon = "👤" if is_user else "🤖"
    bg = "rgba(59,130,246,0.12)" if is_user else "#18181b"
    flat_corner = "border-bottom-right-radius:4px;" if is_user else "border-bottom-left-radius:4px;"
    meta_align = "text-align:right;" if is_user else "text-align:left;"
    border = "border-left:2px solid #f87171;" if flagged and not resolved else ""
    opacity = "opacity:0.35;" if resolved else ""

    return (
        f'<div style="display:flex;flex-direction:column;max-width:82%;align-self:{align};{opacity}">'
        f'<div style="font-size:9px;color:#3f3f46;margin-bottom:2px;padding:0 4px;{meta_align}">'
        f"{icon} {_html.escape(author)} · {_html.escape(str(created))}"
        f"{'  · 🚩' if flagged and not resolved else ''}</div>"
        f'<div style="padding:8px 12px;border-radius:12px;{flat_corner}'
        f'background:{bg};color:#d4d4d8;font-size:12px;line-height:1.5;{border}">'
        f"{_html.escape(text)}</div>"
        f"</div>"
    )


def comment_thread_html(comments: list[dict]) -> str:
    """Render a full comment thread as HTML."""
    return "".join(render_comment_html(c) for c in comments)


def is_recently_done(item: BacklogItem, days: int = 7) -> bool:
    """Return True if item should be visible on the board.

    Open items are always visible. Closed items (accepted, done) are visible only if
    updated within the last `days` days.
    """
    if item.status not in CLOSED_STATUSES:
        return True
    cutoff = date.today() - timedelta(days=days)
    return item.updated >= cutoff


def is_recent_sprint(item: BacklogItem, current_sprint: int, archive_sprints: int = 2) -> bool:
    if item.status not in CLOSED_STATUSES:
        return True
    if item.sprint_target is None:
        return False
    return item.sprint_target >= current_sprint - archive_sprints + 1


def relative_time(dt: date) -> str:
    """Format a date as a relative timestamp for card display."""
    days = (date.today() - dt).days
    if days <= 0:
        return "today"
    if days <= 6:
        return f"{days}d"
    if days <= 28:
        return f"{days // 7}w"
    return dt.strftime("%b %-d")


def format_trend_indicator(current: float, previous: float, lower_is_better: bool = True) -> str:
    if previous == 0:
        return "<span style='color:#71717a;'>→</span>"
    change = (current - previous) / abs(previous)
    if abs(change) <= 0.10:
        return "<span style='color:#71717a;'>→</span>"
    if lower_is_better:
        if change < 0:
            return "<span style='color:#22c55e;'>↓</span>"
        return "<span style='color:#f87171;'>↑</span>"
    else:
        if change > 0:
            return "<span style='color:#22c55e;'>↑</span>"
        return "<span style='color:#f87171;'>↓</span>"


def backlog_dir_mtime(backlog_dir: str | Path) -> float:
    path = Path(backlog_dir)
    if not path.is_dir():
        return 0.0
    return max((f.stat().st_mtime for f in path.glob("*.yaml")), default=0.0)


def score_skill_quality(name: str, description: str, content: str) -> dict:
    breakdown: dict[str, int] = {}
    suggestions: list[str] = []

    # description_length (0-25)
    desc_len = len(description)
    if desc_len < 20:
        breakdown["description_length"] = 0
        suggestions.append("Description too short — aim for 50-150 characters")
    elif desc_len < 50:
        breakdown["description_length"] = 10
        suggestions.append("Description could be more specific")
    elif desc_len <= 150:
        breakdown["description_length"] = 25
    else:
        breakdown["description_length"] = 15
        suggestions.append("Description may be too long — keep under 150 characters")

    # trigger_keywords (0-25)
    trigger_patterns = ["use when", "use this", "do not", "trigger when", "examples:"]
    desc_lower = description.lower()
    trigger_count = sum(1 for p in trigger_patterns if p in desc_lower)
    if trigger_count == 0:
        breakdown["trigger_keywords"] = 0
        suggestions.append("Add trigger keywords like 'Use when...', 'TRIGGER when...'")
    elif trigger_count == 1:
        breakdown["trigger_keywords"] = 15
    else:
        breakdown["trigger_keywords"] = 25

    # action_patterns (0-25)
    action_verbs = ["must", "always", "never", "run", "check", "verify", "create", "add", "follow"]
    action_count = sum(1 for v in action_verbs if _re.search(rf"\b{v}\b", content, _re.IGNORECASE))
    if action_count == 0:
        breakdown["action_patterns"] = 5
        suggestions.append("Add directive language (Must, Always, Never, etc.)")
    elif action_count <= 3:
        breakdown["action_patterns"] = 15
    else:
        breakdown["action_patterns"] = 25

    # content_structure (0-25)
    structure_types = 0
    if _re.search(r"^##\s", content, _re.MULTILINE):
        structure_types += 1
    if "- [ ]" in content:
        structure_types += 1
    if "```" in content:
        structure_types += 1
    if _re.search(r"^\d+\.\s", content, _re.MULTILINE):
        structure_types += 1
    if structure_types == 0:
        breakdown["content_structure"] = 5
        suggestions.append("Add structure with headings (##), checklists (- [ ]), or code blocks")
    elif structure_types <= 2:
        breakdown["content_structure"] = 15
    else:
        breakdown["content_structure"] = 25

    score = sum(breakdown.values())
    return {"score": score, "breakdown": breakdown, "suggestions": suggestions}
