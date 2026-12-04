# plugin/AGENTS.md

Stage 3: the Obsidian plugin "OCR Text Layer" (TypeScript, esbuild, no
React). One action, **Add OCR text layer**, as a thin client: it spawns
`reprocess-raw` and reads what `contracts/` pins (`docs/plugin-roadmap.md`).
Action, settings and smoke test: `docs/review-view.md`.

## Build and ship

- **`main.js` is committed** so a clone runs without Node. After changing
  `src/`, run `npm run build` (tsc check + esbuild) and commit `main.js`
  with it; CI fails when the committed build differs from `src/`.
- Install into a vault: `VAULT_ROOT=<path> plugin/install-plugin.sh --enable`
  (plugin id from `manifest.json`; copies by default, `--build` builds first,
  `--symlink` only outside iCloud). `npm run dev` watches and copies to
  `$OBSIDIAN_PLUGIN_DIR` when set.

## Tests

- Plain `node --test --experimental-strip-types test/*.test.ts`, Node ≥22.6.
  Tests import `src/` modules directly with `.ts` extensions
  (`allowImportingTsExtensions`).
- Keep logic in modules without Obsidian imports (like `ocr-settings.ts`,
  `text-layer.ts`, `conversion-controller.ts`) so it runs under `node --test`.
  Code touching Notices, modals or the settings tab is verified by the smoke
  test in `docs/review-view.md`, and the PR says which steps you ran there.
- ESLint uses `eslint-plugin-obsidianmd`. The `sentence-case` rule covers all
  of `src/`; `no-console` allows `error` and `warn`.
