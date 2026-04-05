"""
github_client.py
Posts inline review comments and summary comment to the PR via GitHub API.
Uses PyGithub for clean API access.
"""

import re
from typing import Any, Dict, List

from github import Github, GithubException


SHERIFF_SIGNATURE = "🤖 Reviewed by [CodeSheriff]"


def _client(token: str) -> Github:
    return Github(token)


# ── inline review comments ────────────────────────────────────────────────────

def post_review_comment(
    token:      str,
    repo_name:  str,
    pr_number:  int,
    commit_sha: str,
    path:       str,
    line:       int,
    body:       str,
) -> bool:
    """Post a single inline comment on a specific line of the PR diff."""
    try:
        g    = _client(token)
        repo = g.get_repo(repo_name)
        pr   = repo.get_pull(pr_number)

        # GitHub requires the comment position in the diff, not the file line number.
        # We get the diff position by mapping the line number.
        position = _line_to_diff_position(pr, path, line)

        if position is None:
            # fallback: post as a regular PR comment mentioning the line
            pr.create_issue_comment(
                f"**{path}** (line {line}):\n\n{body}"
            )
            return True

        commit = repo.get_commit(commit_sha)
        pr.create_review_comment(
            body     = body,
            commit   = commit,
            path     = path,
            position = position,
        )
        print(f"  [github_client] Posted inline comment on {path}:{line}")
        return True

    except GithubException as e:
        print(f"  [github_client] Failed to post comment on {path}:{line}: {e.status} {e.data}")
        # fallback: post as issue comment
        try:
            g    = _client(token)
            repo = g.get_repo(repo_name)
            pr   = repo.get_pull(pr_number)
            pr.create_issue_comment(f"**`{path}` line {line}:**\n\n{body}")
            return True
        except Exception as e2:
            print(f"  [github_client] Fallback also failed: {e2}")
            return False


def _line_to_diff_position(pr: Any, path: str, target_line: int) -> int | None:
    """
    Map a file line number to a GitHub diff position.
    GitHub's review comment API uses 'position' (line in the unified diff),
    not the actual file line number.
    """
    try:
        files = pr.get_files()
        for f in files:
            if f.filename != path:
                continue
            if not f.patch:
                return None
            return _find_position_in_patch(f.patch, target_line)
    except Exception as e:
        print(f"  [github_client] Could not resolve diff position: {e}")
    return None


def _find_position_in_patch(patch: str, target_line: int) -> int | None:
    """
    Walk through the patch and find the diff position for a given new file line.
    diff position = line number within the patch string (1-indexed).
    """
    position    = 0
    new_line    = 0

    for patch_line in patch.splitlines():
        position += 1

        hunk_match = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", patch_line)
        if hunk_match:
            new_line = int(hunk_match.group(1)) - 1
            continue

        if patch_line.startswith("+"):
            new_line += 1
            if new_line == target_line:
                return position
        elif patch_line.startswith("-"):
            pass    # removed lines don't advance new_line
        else:
            new_line += 1
            if new_line == target_line:
                return position

    return None


# ── summary comment ───────────────────────────────────────────────────────────

def post_summary_comment(
    token:        str,
    repo_name:    str,
    pr_number:    int,
    summaries:    List[Dict[str, Any]],
    total_issues: int,
) -> bool:
    """Post the overall review summary as a PR comment."""
    try:
        g    = _client(token)
        repo = g.get_repo(repo_name)
        pr   = repo.get_pull(pr_number)
        body = _build_summary_body(summaries, total_issues)
        pr.create_issue_comment(body)
        print(f"  [github_client] Posted summary comment")
        return True
    except Exception as e:
        print(f"  [github_client] Failed to post summary: {e}")
        return False


def _build_summary_body(summaries: List[Dict[str, Any]], total_issues: int) -> str:
    overall_score = (
        sum(s["score"] for s in summaries) // len(summaries)
        if summaries else 100
    )

    score_bar = _score_bar(overall_score)
    verdict   = _verdict(overall_score, total_issues)

    lines = [
        "## 🤖 CodeSheriff Review",
        "",
        f"{verdict}",
        "",
        f"**Overall score:** {score_bar} `{overall_score}/100`",
        f"**Issues found:** {total_issues}",
        f"**Files reviewed:** {len(summaries)}",
        "",
        "---",
        "",
        "### File breakdown",
        "",
    ]

    for s in summaries:
        score_icon = "🟢" if s["score"] >= 80 else "🟡" if s["score"] >= 60 else "🔴"
        issue_text = f"{s['issues']} issue(s)" if s["issues"] else "no issues"
        lines.append(f"**`{s['filename']}`** {score_icon} `{s['score']}/100` · {issue_text}")
        lines.append(f"> {s['summary']}")
        lines.append("")

    lines += [
        "---",
        "",
        f"*{SHERIFF_SIGNATURE} · Powered by Groq llama-3.1 · [How it works](https://github.com/YOUR_USERNAME/CodeSheriff)*",
    ]

    return "\n".join(lines)


def _score_bar(score: int) -> str:
    filled = score // 10
    empty  = 10 - filled
    return "█" * filled + "░" * empty


def _verdict(score: int, issues: int) -> str:
    if issues == 0:
        return "✅ **Looks good!** No issues found in this PR."
    if score >= 80:
        return f"👍 **Generally good** with {issues} minor suggestion(s)."
    if score >= 60:
        return f"⚠️ **Needs attention** — {issues} issue(s) should be addressed before merging."
    return f"🚨 **Requires changes** — {issues} issue(s) including critical problems found."


# ── cleanup old comments ──────────────────────────────────────────────────────

def delete_old_sheriff_comments(
    token:     str,
    repo_name: str,
    pr_number: int,
) -> None:
    """Delete previous CodeSheriff comments to avoid clutter on re-review."""
    try:
        g    = _client(token)
        repo = g.get_repo(repo_name)
        pr   = repo.get_pull(pr_number)

        # delete old issue (summary) comments
        for comment in pr.get_issue_comments():
            if SHERIFF_SIGNATURE in comment.body:
                comment.delete()
                print(f"  [github_client] Deleted old summary comment {comment.id}")

        # delete old review comments
        for comment in pr.get_review_comments():
            if SHERIFF_SIGNATURE in comment.body:
                comment.delete()
                print(f"  [github_client] Deleted old review comment {comment.id}")

    except Exception as e:
        print(f"  [github_client] Could not clean old comments: {e}")