# contact_creator

## Cursor Cloud specific instructions

Current repository state (as of environment setup): this repo is a **placeholder**. It
contains only `README.md` and this `AGENTS.md` — there is no application source code,
dependency manifest (e.g. `package.json`, `requirements.txt`, `pyproject.toml`,
`go.mod`, `Cargo.toml`), build config, tests, or setup scripts. As a result there is
currently nothing to install, lint, build, run, or test.

Available toolchains on the VM (for whenever code is added): Node.js 22 + npm,
Python 3.12 + pip, Go 1.22, Rust/Cargo 1.83.

The startup update script is intentionally guarded: it detects a dependency manifest
if/when one is added and installs accordingly, and is a safe no-op while the repo is
empty. Once real code lands, update this section with the concrete lint/test/build/run
commands (prefer referencing `package.json` scripts / `Makefile` targets rather than
duplicating them here).
