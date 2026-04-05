"""
CodeSheriff — main entry point
Runs inside GitHub Actions on every PR open / update.
"""

import os
import sys

from diff_parser   import get_pr_diff, parse_diff
from llm_reviewer  import review_file
from github_client import (
    post_review_comment,
    post_summary_comment,
    delete_old_sheriff_comments,
)


# ── config ────────────────────────────────────────────────────────────────────

GROQ_API_KEY = os.environ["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"]
GITHUB_TOKEN = os.environ["GITHUB_TOKEN"]
REPO_NAME    = os.environ["REPO_NAME"]       # e.g. "sourav/ThoughtField"
PR_NUMBER    = int(os.environ["PR_NUMBER"])
BASE_SHA     = os.environ["BASE_SHA"]
HEAD_SHA     = os.environ["HEAD_SHA"]

# File extensions CodeSheriff will review (skip binary / lock files)
REVIEWABLE_EXTENSIONS = {
    ".py", ".ts", ".tsx", ".js", ".jsx",
    ".go", ".java", ".rs", ".c", ".cpp",
    ".cs", ".rb", ".php", ".swift", ".kt",
    ".sql", ".sh", ".yaml", ".yml", ".json",
    ".env.example",
}

MAX_FILES   = 15     # review at most N files per PR (keep Groq rate limits safe)
MAX_LINES   = 300    # skip files with more than N changed lines (too large)


def should_review(filename: str, patch_lines: int) -> bool:
    ext = os.path.splitext(filename)[1].lower()
    if ext not in REVIEWABLE_EXTENSIONS:
        return False
    if patch_lines > MAX_LINES:
        return False
    # skip generated / vendor files
    skip_paths = ["node_modules/", "dist/", "build/", ".min.", "vendor/",
                  "package-lock.json", "yarn.lock", "poetry.lock", "go.sum"]
    return not any(s in filename for s in skip_paths)


def main():
    print(f"[CodeSheriff] Reviewing PR #{PR_NUMBER} in {REPO_NAME}")

    # 1. get the unified diff for this PR
    raw_diff = get_pr_diff(GITHUB_TOKEN, REPO_NAME, BASE_SHA, HEAD_SHA)
    if not raw_diff:
        print("[CodeSheriff] Empty diff — nothing to review.")
        return

    # 2. parse diff into file chunks
    files = parse_diff(raw_diff)
    print(f"[CodeSheriff] Found {len(files)} changed files")

    # 3. filter to reviewable files
    reviewable = [
        f for f in files
        if should_review(f["filename"], f["patch_line_count"])
    ][:MAX_FILES]

    if not reviewable:
        print("[CodeSheriff] No reviewable files in this PR.")
        return

    print(f"[CodeSheriff] Will review {len(reviewable)} file(s):")
    for f in reviewable:
        print(f"  • {f['filename']} (+{f['added']} -{f['removed']})")

    # 4. delete old CodeSheriff comments (avoid spamming on re-review)
    delete_old_sheriff_comments(GITHUB_TOKEN, REPO_NAME, PR_NUMBER)

    # 5. review each file with Groq
    all_issues   = []
    file_summaries = []

    for file_info in reviewable:
        print(f"\n[CodeSheriff] Reviewing {file_info['filename']} ...")
        result = review_file(GROQ_API_KEY, file_info)

        if result["issues"]:
            all_issues.extend(result["issues"])
            for issue in result["issues"]:
                post_review_comment(
                    token      = GITHUB_TOKEN,
                    repo_name  = REPO_NAME,
                    pr_number  = PR_NUMBER,
                    commit_sha = HEAD_SHA,
                    path       = file_info["filename"],
                    line       = issue["line"],
                    body       = format_inline_comment(issue),
                )

        file_summaries.append({
            "filename": file_info["filename"],
            "summary":  result["summary"],
            "score":    result["score"],
            "issues":   len(result["issues"]),
        })

    # 6. post overall summary comment
    post_summary_comment(
        token      = GITHUB_TOKEN,
        repo_name  = REPO_NAME,
        pr_number  = PR_NUMBER,
        summaries  = file_summaries,
        total_issues = len(all_issues),
    )

    print(f"\n[CodeSheriff] Done — {len(all_issues)} issue(s) found across {len(reviewable)} file(s).")


def format_inline_comment(issue: dict) -> str:
    severity_emoji = {
        "critical": "🚨",
        "warning":  "⚠️",
        "info":     "💡",
        "style":    "✨",
    }.get(issue.get("severity", "info"), "💡")

    body = f"{severity_emoji} **CodeSheriff** [{issue['severity'].upper()}]\n\n"
    body += f"**{issue['title']}**\n\n"
    body += f"{issue['description']}\n"

    if issue.get("suggestion"):
        body += f"\n**Suggested fix:**\n```\n{issue['suggestion']}\n```\n"

    body += "\n---\n*🤖 Reviewed by [CodeSheriff](https://github.com/YOUR_USERNAME/CodeSheriff) · Powered by Groq llama-3.1*"
    return body


if __name__ == "__main__":
    # add script dir to path so relative imports work in Actions
    sys.path.insert(0, os.path.dirname(__file__))
    main()