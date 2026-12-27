# Development

## 1. What you need

- Git
- [`uv`](https://docs.astral.sh/uv/) 0.11.21 or later. It installs Python 3.14.
- [Node.js](https://nodejs.org) 24 with npm. If Node is in the project's ignored folder `.tools/node`, the scripts use that one.

macOS, Windows and Linux work the same way. In a Windows terminal, write paths with `\`.

## 2. Set up and run

Install the packages and turn on the check that runs before each commit:

```bash
uv run --no-project --managed-python --python 3.14 scripts/dev/bootstrap.py
```

### Try the latest version

Double-click `try.command` in the folder `scripts/dev` (on Windows `try.cmd`). It builds the interface, starts the latest state of the code, and opens it in the browser. Press Enter in its window to stop it.

It uses its own data folder and its own port, so it never touches an installed version or its data. Both can run at the same time. Changes of the database are applied automatically, after a safety copy.

### Try it with invented data

Double-click `demo.command` in the folder `scripts/dev` (on Windows `demo.cmd`). It does the same as `try.command`, but with an invented household: 19 accounts, two years of entries, investments, budgets and recurring transactions. The first start takes about half a minute.

The button **Reset the demo ...** above every page brings back the original data. So does `demo.command --reset` in a terminal. The demo has its own data, backups and port, and refuses those of the other versions.

### Work on the code

```bash
uv run --directory backend python ../scripts/dev/dev.py
```

The interface reloads when you change it. After changing the backend, stop with Ctrl+C and start again.

| Environment | Data folder | Port |
|---|---|---|
| Production | `PersonalFinanceManager` | 8080 |
| Development | `PersonalFinanceManager-dev` | 8090 |
| Demo | `PersonalFinanceManager-demo` | 8095 |
| Test | A temporary folder, required | Chosen by the test |

`PFM_ENV` selects the environment. `PFM_HOME` selects another data folder. `PFM_STOP_AFTER_SECONDS=90` lets the application stop after 90 seconds without use instead of the minutes in Settings, to try this without waiting. It has no effect on the version with real data.

## 3. Tests and checks

Run everything:

```bash
uv run --directory backend python ../scripts/dev/check.py
```

This takes about two minutes. The parts run side by side, and each can be run alone with its name, for example `check.py backend`:

| Part | What it does |
|---|---|
| `format` | Ruff and ESLint |
| `types` | mypy for macOS, Windows and Linux, TypeScript, and whether the generated API types are current |
| `backend` | Unit, random, integration, security and repository tests |
| `install` | Setup, repair, update and failed updates of a complete copy in a temporary folder |
| `frontend` | Interface tests |
| `browser` | The finished interface in a real browser |

Before a release, add `--every-line`. The program is then killed at every single line of the database code, not only at a selection. This takes a few minutes more.

To run one test while working on it: `uv run --directory backend pytest tests/unit/test_money.py`.

The browser tests use an installed Chrome. To use another browser, set `PFM_TEST_BROWSER` to `msedge`, `firefox` or `webkit`, which is the engine of Safari. The last two need a special test version: `uv run --directory backend playwright install firefox webkit`.

No test needs the internet, except that `install` may download packages that are not yet in the local cache, and once the Pythons for the standalone packages into `.tools/packages`.

### Rules for tests

- Only invented data. Tests use a new temporary folder each, and refuse to start without one. After each run, a check confirms that no folder for real data was touched.
- Work out the expected result separately. Never copy it from the output of the application.
- Two rules of Windows apply to every test on every system: a file that is still open cannot be replaced or deleted, and names of folders contain spaces, Hebrew letters and signs such as `&` and `%`.
- Say **verified** only for a system on which the tests really ran. Otherwise say **expected**. Keep automated tests and a person's own installation apart, as the table in the [README](../README.md#supported-systems) does. Until now, a person has installed it only on Macs with an Intel processor.

## 4. Changing the database

1. Write a new file in `backend/src/pfm/db/migrations/versions/`. Use SQL, strict tables and named constraints.
2. Update the models in `backend/src/pfm/db/models.py`. A test compares them with the migrated database.
3. To change a rule of an existing table, use `rebuild_table`. It keeps triggers and indexes.
4. Add a test that migrates a database from the previous version that contains data.

## 5. Changing the API

The interface uses types generated from the API. After a change, generate them again:

```bash
uv run --directory backend python ../scripts/dev/api_types.py
```

## 6. Changing the launcher

During an update, the launcher of the **old** version starts the server of the **new** one. What they say to each other may therefore be extended, but never changed or removed:

- the commands `pfm serve --instance --report` and `pfm database prepare` and `safety-copy`, with their answers
- the files `server.json` and `start-*.json` in the `run` folder
- the addresses under `/api/launcher/`

The file `scripts/launcher.py` and its commands may be extended in the same way, because shortcuts on users' computers call them.

## 7. GitHub Actions

`.github/workflows/tests.yml` runs the same checks on macOS, Windows and Linux. It has no automatic trigger, so nothing runs until someone starts it by hand on GitHub. It is the easiest way to run the tests on Windows, and it also installs, updates and removes the package for Windows there. You can choose one system or all, and one part of the checks or everything. For a private repository, the time counts against the free minutes of the month, and a Mac counts much more than the others. To run it for every change, add `push` and `pull_request` to its triggers.

## 8. Changing the interface

| What | How |
|---|---|
| Dialogs | `useDialogs().open(...)` shows one above the pages. Never use `alert()`, `confirm()` or `prompt()`. |
| Forms | `useForm` and `FormDialog` show mistakes at their fields and ask before anything typed is lost. |
| Data | Every list has a query in `api/queries.ts`. `useChange` sends a change and then loads everything again. |
| Amounts and dates | Only `lib/money.ts` and `lib/dates.ts` read, format and add them. |
| Tables | The columns have fixed widths, which are set in `components/table.ts` and in the headings. |
| Registers and lists of entries | `features/register`. `useList` holds the rows, the filter, the columns and the active cell, and `EntryTable` shows them. `Grid` knows keys, scrolling and drawing, but nothing about entries. `useTyping` holds what is typed, and `entry.ts` turns the text into what the server expects. `typeAhead.ts` keeps the keys that are pressed while a change is being saved. |
| Shortcuts | `useShortcuts`. Only `lib/keys.ts` knows how the keys are called on a Mac. |
| What a screen reader tells by itself | A region with `aria-live` contains only a sentence, never buttons. Radix does not hide such a region behind an open question. |
| Names in a sentence | `quoted` in `lib/names.ts`, and in `pfm/names.py` on the server. Without it, a Hebrew name can change the order of the words around it. |

The content policy refuses style elements that a script adds. These parts of Radix add some, so they cannot be used: `Dialog.Overlay`, `Select`, `ScrollArea`, and menus without `modal={false}`. The browser tests notice it.

The browser tests use the interface as it was last built. `check.py browser` builds it first. `tests/household.py` creates accounts, categories and payees in one line each, and `tests/interface.py` presses buttons, fills fields by what is written on them, types into a register and reads its rows. `pay_many` writes thousands of entries in a moment.
