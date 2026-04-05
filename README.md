# CodeSheriff 🤖

> AI-powered code review bot for GitHub PRs — 100% free using Groq's llama-3.1.

CodeSheriff automatically reviews every pull request in your repository. It reads the diff, identifies bugs, security issues, and bad practices, then posts inline comments directly on the affected lines.

**Zero API cost** — runs entirely on [Groq's free tier](https://console.groq.com).

---

## What it does

- Posts **inline comments** on specific lines with issues
- Posts a **summary report** on every PR with score, file breakdown, and verdict
- Detects **bugs, security issues, performance problems, and bad practices**
- **Cleans up old comments** automatically when a PR is updated
- Uses **fast model** (llama-3.1-8b-instant) for simple files and **deep model** (llama-3.1-70b-versatile) for complex ones

---

## Setup — 3 steps

### Step 1 — Get your free Groq API key

1. Go to [console.groq.com](https://console.groq.com)
2. Sign up (free, no card needed)
3. Create an API key — copy it

### Step 2 — Add the secret to your GitHub repo

1. Go to your repo → **Settings** → **Secrets and variables** → **Actions**
2. Click **New repository secret**
3. Name: `GROQ_API_KEY`
4. Value: paste your Groq key
5. Click **Add secret**

> `GITHUB_TOKEN` is provided automatically by GitHub Actions — you don't need to add it.

### Step 3 — Copy CodeSheriff into your repo

```bash
# In your repo root:
mkdir -p .github/workflows
mkdir -p .github/codesheriff

# Copy these files from CodeSheriff:
cp code-review.yml          .github/workflows/
cp main.py                  .github/codesheriff/
cp diff_parser.py           .github/codesheriff/
cp llm_reviewer.py          .github/codesheriff/
cp github_client.py         .github/codesheriff/
cp requirements.txt         .github/codesheriff/
```

That's it. Open a PR and CodeSheriff will review it automatically.

---

## Example review output

```
🚨 CodeSheriff [CRITICAL]

**SQL Injection vulnerability**

User input is passed directly into a raw SQL query without sanitization.
An attacker could execute arbitrary SQL commands.

Suggested fix:
cursor.execute("SELECT * FROM users WHERE id = %s", (user_id,))
```

---

## Supported languages

Python · TypeScript · JavaScript · Go · Java · Rust · C/C++ · C# · Ruby · PHP · Swift · Kotlin · SQL · Shell · YAML

---

## Configuration

Edit `.github/codesheriff/main.py` to customize:

```python
REVIEWABLE_EXTENSIONS = {".py", ".ts", ...}   # which files to review
MAX_FILES   = 15    # max files per PR
MAX_LINES   = 300   # skip files with more than N changed lines
```

Edit `.github/codesheriff/llm_reviewer.py` to change models:

```python
FAST_MODEL = "llama-3.1-8b-instant"       # small files
DEEP_MODEL = "llama-3.1-70b-versatile"    # complex files
```

---

## Cost

| Resource      | Cost           |
|---------------|----------------|
| Groq API      | Free tier       |
| GitHub Actions| Free (2000 min/month on free accounts) |
| Hosting       | None needed     |
| **Total**     | **$0.00**       |

---

## Architecture

```
PR opened/updated
       ↓
GitHub Actions triggered (.github/workflows/code-review.yml)
       ↓
main.py — orchestrates the review
       ↓
diff_parser.py — fetches and parses the unified diff
       ↓
llm_reviewer.py — sends each file to Groq llama-3.1
       ↓
github_client.py — posts inline comments + summary
       ↓
PR gets review comments
```

---

## License

MIT
