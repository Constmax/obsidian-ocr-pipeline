# AGENTS.md

OCR pipeline for scanned legal study materials, used inside the user's
Obsidian vault:

- **OCR text layer** (Stage 1, `bin/`): scanned PDF → the same PDF, in place,
  with an invisible text layer.
- **Plugin** (Stage 3, `plugin/`): the Obsidian plugin runs Stage 1 on a PDF
  in the vault.

Stage 2 (`pdf2md/`, PDF → Markdown) and the plugin's Markdown review are
archived at the git tag `pdf2md-archiv`; nothing on `main` builds on them.

The plugin is where the user meets this code. Domain terms: `CONTEXT.md`.

## When work is done

- **Plugin path.** Every PR names the plugin action that runs the changed
  code (for example "OCR text layer on a two-column scan"). Code that no
  plugin action reaches (bench tooling, a flag the plugin never passes, an
  engine the settings do not offer) is preparation: the PR says so and names
  the issue that connects it to the plugin.
- **Real pages.** A quality fix is done when real pages from the user's vault
  change, measured by the reading-order truth set and the Stage-1 benchmark
  (`bench/AGENTS.md`). Synthetic fixtures pin the behaviour, written red
  first with `mattpocock-skills:tdd`; the real pages show that the fix is
  done.
- **Unseen pages.** Before changing a heuristic, name the target pages and
  the measurement that says done. Pages you tuned on stop counting as
  validation.
- **Green.** `make check` passes, the reference docs below are updated in the
  same PR, and an independent review ran with
  `mattpocock-skills:code-review`. Any code review the user asks for uses
  that skill too, not the built-in `/code-review`.

## Working rules

- **Copyright.** Page text and page images of the scans stay in the vault.
  Repo, issues, PRs and commit messages carry ids (`<stem>/pNNN`), geometry
  and fingerprints.
- **Worktree.** Several agent sessions (Claude, Codex, bench runs) share this
  checkout and switch branches in it. Work in your own worktree, one branch
  per issue, and check `git branch --show-current` before every commit and
  push.
- **Queue.** The work order lives in GitHub issues: a tracking issue lists
  its items as sub-issues, in order. Grill a new plan with the user
  (`mattpocock-skills:grilling`) before its sub-issues exist. Record findings
  outside the current issue on the tracking issue or as a new issue, and keep
  them out of the PR.
- **Diagnose first.** For a bug: reproduce it, find the cause, then fix,
  with `mattpocock-skills:diagnosing-bugs`. The PR states the cause.
- **Language.** Code, comments, commit messages, `docs/` and the AGENTS
  files are English. `README.md` and `bench/ERGEBNIS.md` are German, and so
  are the vault-side `skill/SKILL.md` and `docs/log-und-git.md` where they
  quote the vault. Docs use the English option names.

## Before you change

| Area | Read first |
|---|---|
| `plugin/` | `plugin/AGENTS.md` |
| `bin/`, the Stage-1 engines | `bin/AGENTS.md` |
| `bench/`, `ocrmypdf_paddle/`, reading order | `bench/AGENTS.md` |
| anything the plugin reads from a CLI: exit codes, message lines | `docs/cli-contract.md` and `contracts/`; Python and TypeScript tests both read them, so change both sides in one PR |
| setup, venvs, `setup.sh`, `install.sh` | `docs/installation.md` |
| a design decision | the design records below, and `docs/adr/` once it exists (created lazily) |

## Commands

- `make test-fast`: unit tests, a few seconds. `make check`: everything CI
  runs, one target per CI job. Mark a test `@pytest.mark.slow` when it runs a
  CLI or pipeline end to end.
- While iterating, run `make test-fast` and the tests your change touches;
  run `make check` once before the PR. It takes a machine-wide lock, so a
  second run waits for the first instead of overloading the machine. With
  `pytest-xdist` installed for `PYTHON` (`python3 -m pip install
  pytest-xdist`) the Python tests run on all cores.
- `./setup.sh` is the one installation path (idempotent); `install.sh` and
  `plugin/install-plugin.sh` are building blocks it calls. venvs live under
  `VENV_ROOT` (default `~/.venvs`): `ocrmypdf`.
- Claude Code on the web: the SessionStart hook installs the CI toolchain in
  the background. `make check` is ready once `$VENV_ROOT/.session-start.done`
  exists.

## Docs

Reference docs describe what the code does now. Update them in the same PR as
the code:

- `docs/scripts-detail.md`: flags of Stage 1
- `docs/plugin.md`: the plugin's action, settings and smoke test
- `docs/installation.md`: setup troubleshooting, which venv holds what
- `CHANGELOG.md`: a line per user-visible change under the next version;
  a release sets the version in `plugin/manifest.json`, `package.json`,
  `package-lock.json` and `versions.json` (a plugin test keeps them equal),
  then publishes a GitHub release on that tag, and `release.yml` attaches the
  plugin files (README, section Release)
- `docs/vault-integration.md`, `docs/log-und-git.md`,
  `skill/SKILL.md`: vault-side conventions for the Claude skill (the vault
  keeps its own, diverged copy under `.claude/skills/pdf-jura-workflow/`)

Design records hold the reasoning behind decisions; the status header at the
top says what is done: `docs/plugin-roadmap.md` (thin client),
`docs/stage1-ui.md` (OCR text layer action), `docs/paddle-textlayer.md`
(PaddleOCR engine), `docs/BUGREPORT-2026-07-06-split-merge.md` (why the B5
gate exists).

## Agent skills

`mattpocock-skills:*` are Claude Code plugin skills, enabled for this repo in
`.claude/settings.json`. Where a rule names one, a Claude agent runs that
skill; other agents (Codex) apply the rule itself.

- **Issue tracker:** GitHub Issues on `Constmax/obsidian-ocr-pipeline` via
  `gh`; see `docs/agents/issue-tracker.md`.
- **Triage labels:** `needs-triage`, `needs-info`, `ready-for-agent`,
  `ready-for-human`, `wontfix`; see `docs/agents/triage-labels.md`.
- **Domain docs:** single context, root `CONTEXT.md` + `docs/adr/` (created
  lazily); see `docs/agents/domain.md`. Sharpen a term or record a decision
  with `mattpocock-skills:domain-modeling`.
- **Agent docs:** `mattpocock-skills:writing-for-agents` when editing an
  AGENTS file, `CLAUDE.md` or `skill/SKILL.md`.
