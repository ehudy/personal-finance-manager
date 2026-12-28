# Development rules

Personal Finance Manager: a self-hosted, single-user personal finance web application for macOS and Windows. Developed on a Mac.

## Where the truth is

- `docs/DECISIONS.md`: decisions and their reasons. Read before designing anything.
- `docs/ACCOUNTING_RULES.md` and `docs/INVESTMENT_RULES.md`: read before touching any calculation.
- `docs/DATABASE_SCHEMA.md` and `docs/schema/proposed_schema.sql`: read before touching the database.
- `docs/DEVELOPMENT.md`: commands for running, testing and building.
- `docs/SECURITY.md`, `docs/BACKUP_RESTORE.md`, `docs/RELEASING.md`: read for work in those areas.

## Working method

- Usable functions come first: targeted tests for what is new, the usual `check.py` at milestones, Chrome only. No exhaustive crash, mutation or random runs, repeated reviews, benchmarks or installation rehearsals unless a change directly calls for them. Never save on exact money, data integrity or security.
- Record problems that are not critical instead of growing the task. Do not redo finished work.
- Decide ordinary technical questions yourself and record them in `docs/DECISIONS.md`. Ask the maintainer about material accounting, security and functional questions. Never assume one of those silently.
- Never remove agreed functionality or add a cloud service without approval. Add a dependency only when it is approved and needed now.
- Never say something works unless it was tested. Keep "verified" and "expected" apart for each operating system.
- Change the documents and `CHANGELOG.md` in the same commit as the code. Commit locally after each milestone.
- A release follows `docs/RELEASING.md`, section 3, up to the files in `dist/`. The maintainer publishes them.

## Tests and GitHub Actions

- Ordinary testing runs locally, on the maintainer's Mac, with targeted tests for what changed. Do not run the complete check or other exhaustive tests repeatedly.
- Never run GitHub Actions without the maintainer's explicit approval. This includes repeating a run.
- The workflows start only by hand (`workflow_dispatch`). Never add a trigger for pushes, commits, pull requests, releases or a schedule.
- No tests on other systems, unless a specific issue justifies them and the maintainer approves.
- Never use paid resources of GitHub.
- Keep the existing tests and workflows for later use, and do not delete the results of earlier runs unnecessarily.

## Never without the maintainer's explicit approval

- Create a remote repository, push, publish, upload, run GitHub Actions, or change what starts them.
- Accept connections from anywhere but this computer.
- Choose or change the license.

## Cross-platform

- macOS and Windows are equal. Linux is best effort.
- Operating-system differences live only in `pfm/system`. A test enforces this.
- `pfm/system` and `pfm/launcher` use only Python's standard library, because updates replace the other packages.
- An old launcher starts the new server during an update. What they say to each other may only be extended: `docs/DEVELOPMENT.md`, section 6.
- Start our own programs only with `settings.for_programs()`, never with the plain environment. Otherwise a test could reach real data.
- Use `pathlib`, name the encoding when opening a file, and never assume a path without spaces or with only English letters.
- Keep shell and `.cmd` files minimal. Logic belongs in the Python launcher.

## Money

- Python `Decimal` only. No `float` anywhere near an amount, quantity, price or rate.
- Stored as scaled whole numbers. The column suffix gives the scale: `_minor`, `_e8`, `_e10`.
- SQL may add, subtract and compare these values. Never multiply, divide, `AVG` or `TOTAL` them in SQL.
- Sent through the API as text. In TypeScript, never use `number`, `parseFloat` or `Number()` for them.
- When dividing an amount, use `pfm.money.allocate` so that the parts equal the whole.
- Only the ledger module writes transactions, postings and lots.
- Read balances through the `active_postings` view, so deleted transactions are never counted.
- SQLite adds up and selects, and returns only the rows that are shown. Never fetch all rows of an account into Python: several requests at once then block each other for many seconds (decision A40).

## Database

- Changes only through Alembic migrations, written as SQL. Name every constraint. Every table is `STRICT`.
- A `CHECK` that evaluates to NULL passes. Use `IS NULL` or `coalesce()` for nullable columns.
- To rebuild a table, use `rebuild_table` from `pfm.db.rebuild`. It keeps triggers and indexes.
- Every new table is part of the portable backup by itself. Give it a record in `full_household` in `test_backups.py`, or that test fails.
- Refuse SQLite older than 3.51.3.
- Never reset, delete or overwrite a production database. Migrations run on a copy.

## Privacy

- Nothing in the code or documents may name a real person, computer or folder. The commit check also refuses the words listed in the ignored file `.private-words`.
- Never commit a database, backup, Quicken file, bank statement, spreadsheet or secret. Do not weaken `.gitignore` or the data guard.
- Test files use fictional data, live in `backend/tests/fixtures/`, and have names starting with `fictional_`.
- No payees, amounts, account names or keys in logs.

## Interface

- Custom dialogs only. Never `alert()`, `confirm()`, `prompt()` or a `beforeunload` dialog.
- English, left-to-right, light theme, dates as DD/MM/YYYY. User data may be in any language.
- Keyboard first. Do not use shortcuts that browsers reserve, such as Ctrl or Cmd with N, T or W.
- No fonts, scripts or images from the internet.

## Environment

- Python 3.14 through `uv` only, never a Python that is already installed.
- Node 24 only for the interface, from the ignored folder `.tools/node` if it is there. Do not change a Node.js that is already installed, because other projects may use it.
- TypeScript stays on 5.9 until the tools listed in decision A2 support a newer version.
