# CI Integration Example (GitHub Actions)

> **Status:** This workflow is an **example only** and has **not been run against a real GitHub repository**.

You can use [`scripts/why_check.py`](../scripts/why_check.py) in a pull request workflow to flag changes to configuration or operational rule files before merge. The script uses only the Python standard library and returns:

| Exit code | Meaning |
| --- | --- |
| `0` | `Safe to remove` |
| `1` | `Keep` |
| `2` | `Ask someone` |
| `3` | Error, incomplete run, or timeout |

## Example Workflow

Save as `.github/workflows/why-check.yml` and set the repository variable `WHY_API_BASE` to a reachable deployment URL:

```yaml
name: Rule Reason Check

on:
  pull_request:
    paths:
      - "config/**"
      - "rules/**"
      - "settings.yaml"

permissions:
  pull-requests: write
  contents: read

jobs:
  why-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Run Why Is This Here? check
        id: check
        continue-on-error: true
        env:
          WHY_API_BASE: ${{ vars.WHY_API_BASE }}
        run: |
          set +e
          OUTPUT=$(python scripts/why_check.py "Can I remove the 30-second delay before retrying a payment?" --timeout 90 2>&1)
          CODE=$?
          {
            echo "code=$CODE"
            echo "body<<EOF"
            echo "$OUTPUT"
            echo "EOF"
          } >> "$GITHUB_OUTPUT"
          exit 0

      - name: Comment result on PR
        uses: actions/github-script@v7
        env:
          CHECK_CODE: ${{ steps.check.outputs.code }}
          CHECK_BODY: ${{ steps.check.outputs.body }}
        with:
          script: |
            const body = [
              "### Why Is This Here? (Advisory Check)",
              "",
              "```text",
              process.env.CHECK_BODY || "No output returned.",
              "```",
              "",
              `_Exit code: \`${process.env.CHECK_CODE}\` (0 = Safe to remove, 1 = Keep, 2 = Ask someone, 3 = Error)._`,
            ].join("\n");
            await github.rest.issues.createComment({
              owner: context.repo.owner,
              repo: context.repo.repo,
              issue_number: context.issue.number,
              body,
            });
```

## Notes
- In production, generate the question from the PR diff or linked rule identifier instead of hardcoding a sample question.
- Keep this check advisory (`continue-on-error: true`) until your team has recorded reasons for all critical rules.
- Against a Vercel deployment with ephemeral SQLite, the check still works as long as `POST /api/cases` completes synchronously; for polling-heavy deployments, run the backend on a persistent single process.
