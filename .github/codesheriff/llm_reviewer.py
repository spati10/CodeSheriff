"""
llm_reviewer.py
Sends file diff to Groq (free tier) and parses structured review output.
Uses llama-3.1-8b-instant for speed and llama-3.1-70b-versatile for complex files.
"""

import json
import re
import os
from typing import Any, Dict, List

from groq import Groq

# ── model selection ───────────────────────────────────────────────────────────

FAST_MODEL = "llama-3.1-8b-instant"       # used for small / simple files
DEEP_MODEL = "llama-3.1-70b-versatile"    # used for large / complex files

# files that deserve deeper analysis
DEEP_REVIEW_EXTENSIONS = {".py", ".ts", ".tsx", ".go", ".java", ".rs", ".cs", ".sql"}
DEEP_REVIEW_LINE_THRESHOLD = 80   # use deep model if >80 changed lines


def select_model(file_info: Dict[str, Any]) -> str:
    ext       = os.path.splitext(file_info["filename"])[1].lower()
    big_file  = file_info["patch_line_count"] > DEEP_REVIEW_LINE_THRESHOLD
    complex_ext = ext in DEEP_REVIEW_EXTENSIONS
    return DEEP_MODEL if (big_file or complex_ext) else FAST_MODEL


# ── system prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are CodeSheriff, an expert senior software engineer performing code review.
You review code diffs and provide precise, actionable feedback.

Your job:
1. Identify bugs, security issues, performance problems, and code style issues.
2. Focus only on the CHANGED lines (lines starting with + in the diff).
3. Be specific — reference exact line numbers from the new file.
4. Be constructive — suggest fixes, not just complaints.
5. Ignore minor whitespace or formatting unless it's a real problem.

Severity levels:
- critical: will cause bugs, crashes, or security vulnerabilities
- warning:  likely causes problems, poor performance, or edge case failures
- info:     best practice violations, maintainability concerns
- style:    code style or naming issues (use sparingly)

You MUST respond with valid JSON only. No markdown, no explanation outside the JSON.
Use this exact structure:

{
  "summary": "One paragraph overview of the change and its quality.",
  "score": 85,
  "issues": [
    {
      "line": 42,
      "severity": "warning",
      "title": "Short issue title",
      "description": "Clear explanation of why this is a problem.",
      "suggestion": "Optional: specific fix or improved code snippet"
    }
  ]
}

- score: integer 0-100 representing overall code quality (100 = perfect)
- issues: empty array [] if the code looks good
- line: the NEW file line number where the issue exists
- If you cannot determine the exact line, use the closest line number from the diff
"""


# ── main review function ──────────────────────────────────────────────────────

def review_file(api_key: str, file_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    Send a file diff to Groq and return structured review results.

    Returns:
        {
            summary: str,
            score:   int,
            issues:  [{ line, severity, title, description, suggestion }]
        }
    """
    client = Groq(api_key=api_key)
    model  = select_model(file_info)

    prompt = _build_prompt(file_info)

    try:
        response = client.chat.completions.create(
            model       = model,
            messages    = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": prompt},
            ],
            temperature = 0.1,    # low temperature = consistent, precise output
            max_tokens  = 2048,
        )

        raw = response.choices[0].message.content.strip()
        print(f"  [llm_reviewer] Model: {model} | Tokens: {response.usage.total_tokens}")
        return _parse_response(raw, file_info)

    except Exception as e:
        print(f"  [llm_reviewer] Error calling Groq: {e}")
        return _empty_result(f"Could not complete review: {e}")


# ── helpers ───────────────────────────────────────────────────────────────────

def _build_prompt(file_info: Dict[str, Any]) -> str:
    filename = file_info["filename"]
    added    = file_info["added"]
    removed  = file_info["removed"]
    patch    = _truncate_patch(file_info["patch"], max_chars=6000)

    return f"""Review this code change:

File: {filename}
Changes: +{added} lines added, -{removed} lines removed

Diff:
```
{patch}
```

Identify any issues in the ADDED lines only. Return JSON as specified."""


def _truncate_patch(patch: str, max_chars: int) -> str:
    """Truncate very large patches to avoid token limits."""
    if len(patch) <= max_chars:
        return patch
    truncated = patch[:max_chars]
    return truncated + "\n\n... [diff truncated — showing first portion only]"


def _parse_response(raw: str, file_info: Dict[str, Any]) -> Dict[str, Any]:
    """Parse and validate the JSON response from Groq."""
    # strip any markdown code fences Groq might add despite instructions
    cleaned = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        # try to extract JSON object from response
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            try:
                data = json.loads(match.group())
            except json.JSONDecodeError:
                print(f"  [llm_reviewer] Could not parse JSON response")
                return _empty_result("Response parse error")
        else:
            return _empty_result("No JSON found in response")

    # validate and sanitize
    valid_issues = []
    changed_lines = _get_all_new_lines(file_info)

    for issue in data.get("issues", []):
        line = issue.get("line")
        if not isinstance(line, int) or line < 1:
            continue

        # snap to nearest valid changed line if exact line not in diff
        if line not in changed_lines and changed_lines:
            line = min(changed_lines, key=lambda x: abs(x - line))

        severity = issue.get("severity", "info")
        if severity not in ("critical", "warning", "info", "style"):
            severity = "info"

        valid_issues.append({
            "line":        line,
            "severity":    severity,
            "title":       str(issue.get("title", "Code issue"))[:100],
            "description": str(issue.get("description", ""))[:500],
            "suggestion":  str(issue.get("suggestion", ""))[:500],
        })

    return {
        "summary": str(data.get("summary", "Review complete."))[:1000],
        "score":   min(100, max(0, int(data.get("score", 80)))),
        "issues":  valid_issues,
    }


def _get_all_new_lines(file_info: Dict[str, Any]) -> List[int]:
    """Return all new file line numbers that appear in the diff."""
    lines = []
    for hunk in file_info.get("hunks", []):
        for ln in hunk["lines"]:
            if ln["line_num"] is not None:
                lines.append(ln["line_num"])
    return lines


def _empty_result(reason: str) -> Dict[str, Any]:
    return {"summary": reason, "score": 80, "issues": []}