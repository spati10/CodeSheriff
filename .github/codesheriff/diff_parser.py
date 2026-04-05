"""
diff_parser.py
Fetches the PR diff from GitHub and parses it into structured file chunks.
"""

import subprocess
import re
from typing import List, Dict, Any


def get_pr_diff(token: str, repo_name: str, base_sha: str, head_sha: str) -> str:
    """
    Get the unified diff between base and head SHA using git.
    We're already in the checked-out repo inside GitHub Actions.
    """
    try:
        result = subprocess.run(
            ["git", "diff", f"{base_sha}...{head_sha}"],
            capture_output=True, text=True, check=True,
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        print(f"[diff_parser] git diff failed: {e.stderr}")
        # fallback: try GitHub API diff endpoint
        return _fetch_diff_via_api(token, repo_name, base_sha, head_sha)


def _fetch_diff_via_api(token: str, repo_name: str, base_sha: str, head_sha: str) -> str:
    """Fallback: fetch diff via GitHub compare API."""
    import urllib.request
    import urllib.error

    url = f"https://api.github.com/repos/{repo_name}/compare/{base_sha}...{head_sha}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept":        "application/vnd.github.v3.diff",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.read().decode("utf-8")
    except urllib.error.URLError as e:
        print(f"[diff_parser] API fallback failed: {e}")
        return ""


def parse_diff(raw_diff: str) -> List[Dict[str, Any]]:
    """
    Parse a unified diff string into a list of file-level dicts:
    {
        filename:        str,
        old_filename:    str | None,
        patch:           str,            # full patch text for this file
        patch_line_count: int,
        added:           int,
        removed:         int,
        hunks:           list of hunk dicts
    }
    """
    files = []
    current_file = None
    current_lines = []
    added = removed = 0

    for line in raw_diff.splitlines(keepends=True):

        # new file block
        if line.startswith("diff --git "):
            if current_file:
                _finalize_file(current_file, current_lines, added, removed, files)
            current_file = {"filename": None, "old_filename": None}
            current_lines = [line]
            added = removed = 0

        elif line.startswith("--- ") and current_file is not None:
            old = line[4:].strip()
            current_file["old_filename"] = None if old == "/dev/null" else old.lstrip("a/")
            current_lines.append(line)

        elif line.startswith("+++ ") and current_file is not None:
            new = line[4:].strip()
            current_file["filename"] = None if new == "/dev/null" else new.lstrip("b/")
            current_lines.append(line)

        elif current_file is not None:
            current_lines.append(line)
            if line.startswith("+") and not line.startswith("+++"):
                added += 1
            elif line.startswith("-") and not line.startswith("---"):
                removed += 1

    if current_file:
        _finalize_file(current_file, current_lines, added, removed, files)

    # filter out deleted files (filename is None) and rename-only diffs
    return [f for f in files if f["filename"] and f["patch"].strip()]


def _finalize_file(file_info, lines, added, removed, out):
    patch = "".join(lines)
    out.append({
        **file_info,
        "patch":            patch,
        "patch_line_count": len(lines),
        "added":            added,
        "removed":          removed,
        "hunks":            _extract_hunks(patch),
    })


def _extract_hunks(patch: str) -> List[Dict[str, Any]]:
    """
    Parse patch into hunks with line number mappings.
    Returns list of {header, start_line, lines: [...]}
    """
    hunks = []
    current_hunk = None
    new_line_num  = 0

    for line in patch.splitlines():
        hunk_match = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if hunk_match:
            if current_hunk:
                hunks.append(current_hunk)
            new_line_num  = int(hunk_match.group(1))
            current_hunk  = {"header": line, "start_line": new_line_num, "lines": []}
        elif current_hunk is not None:
            if line.startswith("+"):
                current_hunk["lines"].append({
                    "content":    line[1:],
                    "line_num":   new_line_num,
                    "change_type": "added",
                })
                new_line_num += 1
            elif line.startswith("-"):
                current_hunk["lines"].append({
                    "content":    line[1:],
                    "line_num":   None,
                    "change_type": "removed",
                })
            else:
                new_line_num += 1

    if current_hunk:
        hunks.append(current_hunk)

    return hunks


def get_changed_lines_map(file_info: Dict[str, Any]) -> Dict[int, str]:
    """
    Returns {line_number: line_content} for all added lines.
    Used to map LLM issue line numbers back to real PR positions.
    """
    mapping = {}
    for hunk in file_info.get("hunks", []):
        for ln in hunk["lines"]:
            if ln["change_type"] == "added" and ln["line_num"] is not None:
                mapping[ln["line_num"]] = ln["content"]
    return mapping