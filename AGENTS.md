# Agents

Project rules for all coding agents live in [`CLAUDE.md`](CLAUDE.md) — read it first before making changes. Cross-agent coordination rules (worktrees, handoffs, attribution, and keeping unfixed security findings private) live in [`docs/MULTI_AGENT_WORKFLOW.md`](docs/MULTI_AGENT_WORKFLOW.md).

## Roles

- **Code & Security Reviewer:** **Antigravity (Gemini 3.1 Pro)** — performs independent read-only security and code reviews against pinned commits/PRs, verifies prior findings, runs the full offscreen test suite, and hands off unfixed security findings privately (`.handoff/`, gitignored) before any public disclosure.
- **Attribution:** Commits authored or co-authored by agents include a `Co-Authored-By:` trailer and use the repository's noreply GitHub email.
