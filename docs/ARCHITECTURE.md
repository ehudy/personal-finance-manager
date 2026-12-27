# Architecture

A self-hosted personal finance application. Each user installs it on their own computer, opens it in their normal web browser, and keeps their own data. There is no central server and no shared database.

## 1. One installation

```mermaid
flowchart LR
  subgraph source["Where the application comes from"]
    git["Git repository"]
    zip["Package or archive of a release"]
  end
  subgraph computer["One computer: macOS, Windows or Linux"]
    app["Application folder: code only"]
    server["Local server on 127.0.0.1"]
    browser["Default web browser"]
    subgraph data["Data folder"]
      db[("SQLite database")]
      cfg["Settings of this computer, logs, safety copies"]
    end
    bak["Backup folder or USB drive"]
  end
  git -->|setup, update| app
  zip -->|setup, update| app
  app --> server
  browser <--> server
  server --- db
  server --- cfg
  db -->|"backup, on request"| bak
```

- Code and data are in separate folders. Updating or deleting the application folder never touches the data.
- Installations never exchange data. To move to another computer, restore a backup there: see [BACKUP_RESTORE.md](BACKUP_RESTORE.md#6-moving-to-another-computer).
- Nothing in the code refers to a particular person, computer or folder.

Barriers that keep financial data out of the source repository:

1. Databases are stored outside the project folder.
2. `.gitignore` blocks databases, backups, Quicken files and spreadsheets.
3. A check before each commit refuses such files even if someone forces them. It looks at the content, not only the file name.
4. The same check is part of the tests on GitHub.

## 2. Supported systems

| System | Status |
|---|---|
| macOS 13 or later, Intel and Apple silicon | Supported |
| Windows 10 and 11, 64-bit | Supported |
| Linux, 64-bit | Expected to work, best effort |

"Supported" describes the intention. The [README](../README.md#supported-systems) says what has really been tested.

Browsers: current versions of Chrome, Edge, Safari and Firefox.

## 3. Technology stack

Exact versions are locked in `backend/uv.lock` and `frontend/package-lock.json`. All packages with their licenses: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

| Part | Version | Note |
|---|---|---|
| Python | 3.14 | Installed by `uv`. Security updates until October 2030. |
| FastAPI | 0.168.4 | With Uvicorn 0.58.0 and Pydantic 2.14.4 |
| SQLAlchemy | 2.1.10 | |
| Alembic | 1.20.1 | |
| SQLite | 3.51.3 or later | Checked at every start |
| openpyxl | 3.1.5 | `.xlsx` only |
| React | 19.3.1 | |
| TypeScript | 5.9.3 | Not 7: see decision A2 |
| Vite | 8.4.5 | |
| Tailwind CSS | 4.3.5 | |
| shadcn/ui | 4.24.1 | Components are copied into the project as source |
| TanStack Table | 9.3.6 | The columns of the register: see decision A40 |
| Recharts | 3.11.3 | It only draws: see decision A92 |
| Pytest | 9.2.0 | |
| Playwright | 1.66.1 | Used from Python, so one test runner covers everything |

| Other packages | Purpose | Needed by users? |
|---|---|---|
| `uv` | Installs Python and the exact packages | Yes |
| React Router, TanStack Query, TanStack Virtual, Radix UI, Lucide icons | Navigation, data refresh, long tables, dialogs, icons | Only inside the finished interface |
| Hypothesis, Ruff, mypy | Backend tests and code checks | No |
| Vitest, Testing Library, jsdom, ESLint, typescript-eslint, openapi-typescript | Interface tests, code checks, API types | No |

A package is added only when it is really needed.

## 4. How it runs

One Python process does everything. It serves the interface and the API on `http://127.0.0.1:8080`, and is the only program that opens the database. Docker, Node.js and a desktop framework are not needed.

- The API uses ordinary synchronous code. Reads can run side by side. Writes go through one lock, and each write is a single database transaction.
- Only the ledger module may write transactions, postings and lots. Every other module asks it to.
- Calculation code (money, ledger rules, lots) is separate from the web and database code, so it can be tested alone.
- A report is calculated once, in one general form. The page, Excel and CSV show this same form.
- Recurring transactions are processed at startup and when the date changes while the application is open.

## 5. Project structure

```text
├── README.md  LICENSE  CONTRIBUTING.md  CHANGELOG.md  CLAUDE.md
├── config.example.toml           example of the settings file
├── .github/workflows/            tests on GitHub, started by hand
├── docs/
├── backend/
│   ├── pyproject.toml  uv.lock
│   ├── src/pfm/
│   │   ├── launcher/             setup, start, stop, status, update, backup, restore, demo
│   │   ├── system/               everything that differs between operating systems
│   │   ├── config/               folders, port, environments
│   │   ├── security/             host, origin and session checks
│   │   ├── db/                   connections, models, migrations
│   │   ├── backup/               safety copies, backups, restoring
│   │   ├── money/                Decimal rules, rounding, allocation
│   │   ├── api/                  web application and its routes
│   │   ├── web/                  finished interface (generated, not in main)
│   │   ├── demo/                 the invented household of the demo
│   │   ├── ledger/               accounting engine
│   │   ├── accounts/             accounts, their types and subtypes
│   │   ├── categories.py  payees.py  preferences.py
│   │   ├── activity.py           stopping when nobody uses it
│   │   ├── online.py  updates.py  requests to the internet, and looking for a new version
│   │   ├── names.py  fields.py  editing.py  clock.py  shared by the parts above
│   │   ├── register/             entries, running balances, search, suggestions, drafts, columns
│   │   ├── currencies/           rates and replaceable providers
│   │   ├── investments/          lots, cost methods, performance
│   │   ├── valuations/           stated values of pension funds and other assets
│   │   ├── reconciliation/       statements and files of the bank
│   │   ├── quicken/              reading QIF files, the plan, writing it, the report
│   │   ├── recurring/            what comes again, and what has come
│   │   ├── budgets/              plans, compared with what was spent
│   │   └── reports/              the dashboard, all reports, their files, and the entries behind each number
│   └── tests/
│       ├── household.py          creates fictional accounts, categories and payees
│       ├── interface.py          uses the pages as a user does
│       ├── unit/  integration/  security/
│       ├── install/              setup and updates of a complete copy
│       ├── browser/              the interface in a real browser
│       └── repo/                 rules of this repository
├── frontend/
│   └── src/
│       ├── app/                  addresses, sidebar, messages when a page cannot be shown
│       ├── api/                  generated types and calls
│       ├── features/             one folder per area
│       ├── components/           shared parts: dialogs, forms, fields, menus, tables
│       └── lib/                  exact amounts, dates, sorting
└── scripts/
    ├── launcher.py               starts the launcher
    ├── run.sh  run.cmd           find Python and call launcher.py
    ├── macos/  windows/          files to double-click
    └── dev/                      development server, tests, releases, data guard
```

## 6. Folders on each computer

| | Windows | macOS | Linux |
|---|---|---|---|
| Data folder | `%LOCALAPPDATA%\PersonalFinanceManager` | `~/Library/Application Support/PersonalFinanceManager` | `~/.local/share/personal-finance-manager` |
| Backups (default) | `PersonalFinanceManager Backups` in the user's folder | The same | The same |
| Application | Wherever the user puts it | The same | The same |

Inside the data folder:

| Item | Content |
|---|---|
| `config.toml` | Settings of this computer: port, a different place for the data |
| `backup-folder.txt` | Where backups go, if another folder than the standard one was chosen |
| `pfm.sqlite3` | The database |
| `safety/` | Safety copies made before migrations, updates and restores |
| `logs/` | Diagnostic logs |
| `run/` | Lock and connection details while the application runs |

Settings that belong to one computer are in `config.toml` and `backup-folder.txt`, not in the database. Restoring a backup on another computer therefore does not bring wrong paths.

There are four environments: production, development, demo and test. Each has its own folder and port, and every database records which one it belongs to. The application refuses to open a database of the wrong kind. Tests refuse to run without a temporary folder of their own.

## 7. Setup, start, stop and update

All commands go through one launcher, `scripts/launcher.py`, on every system. The files to double-click only find Python and call it.

**Setup** installs the exact packages and checks that they work, creates the data folder and an empty database, creates a shortcut, and starts the application. Running it again repairs the installation and keeps the data.

**Start:**

1. If the application is already running, only open the browser. If an older version is still running, replace it.
2. Take a lock on the data folder. The operating system releases it even after a crash, so an old lock cannot block the next start.
3. Check the SQLite version, the folder, and the database: its kind, its version and its integrity.
4. If the database is older than the application, migrate it safely ([DATABASE_SCHEMA.md, section 7](DATABASE_SCHEMA.md#7-deleting-and-migrating)).
5. Start the server in the background and wait until it reports healthy.
6. Open the default browser with a one-time key.

If a step fails, the terminal or a page in the browser explains the problem in plain words, for example that another program uses port 8080.

**Stop** asks the server to finish the current write and close the database. If it does not respond, the launcher checks that the process really is this application before ending it.

The server also stops by itself when nobody has used any page for a while (decision A107). The next start is as usual.

**Update** (for an installation made with Git) downloads the new version, accepts only a direct continuation of the installed one, and asks before changing anything. Then:

1. Stop the application, make a safety copy of the database, and check the copy.
2. Switch to the new version and install its exact packages.
3. Start it, which migrates the database, and check its health.
4. If anything fails, or the user presses Ctrl+C, return to the previous version and the previous database.

An installation made from an archive is updated by unpacking the new version and running its setup. The data folder is found automatically. Versions and releases are described in [RELEASING.md](RELEASING.md).

**A standalone package** has the same folder with one addition: `python/`, a complete Python with the packages. Where it exists, the launcher uses it, installs nothing, and never changes a file of the application. On a Mac this folder is inside `Personal Finance Manager.app`, whose start file only calls the launcher. A new version replaces the old application, and its first start migrates the database as above. The packages are made by `scripts/dev/package.py`.

## 8. What differs between operating systems

Everything below is in the package `pfm.system`. A test refuses system checks anywhere else.

| Difference | Windows | macOS and Linux |
|---|---|---|
| Lock on the data folder | `msvcrt` | `fcntl` |
| Running in the background | A process without a window | A separate session |
| Keeping the port to itself | Exclusive use of the address | Default behaviour |
| Private files | Protected by the user's own folder | Readable only by the user |
| Shortcut | Desktop shortcut | Desktop file on macOS, application menu entry on Linux |
| Saving through a power failure | Normal flush | Full flush on macOS (decision A15) |
| Recognizing synchronized folders | OneDrive, iCloud, Dropbox, Google Drive | iCloud, OneDrive, Dropbox, Google Drive |

## 9. The API

- Amounts, quantities and rates are sent as text such as `"1234.50"`, never as JSON numbers, because browsers would turn those into floating point.
- Pressing Enter twice cannot create anything twice. Accounts, categories and payees have unique names, and every new entry carries a unique request number. If the same one arrives again, the first is confirmed, and a different content is refused.
- Every edit carries the version it started from. If the same record was changed in another tab, the second save is refused and explained.
- After every change the interface loads its lists again (decision A36). A register loads only the rows it shows. An answer that was on its way during the change is asked for once more, because it could still be without it.
- Errors carry a code, a sentence for the user, and what to do. If one field is the cause, they name it, and the message appears there.

## 10. The transaction register

This is the most important screen and the hardest part of the interface. How to use it is described in the user guide, sections [7](USER_GUIDE.md#7-entering-transactions) and [8](USER_GUIDE.md#8-finding-transactions).

- SQLite calculates the running balances over the whole account, searches and sorts. Only the visible window of rows leaves it (decision A40). Hidden and filtered rows still count.
- The registers, the list of all entries and the recycle bin are the same query with a different source, so all of them can be searched and sorted in the same way.
- The interface sees every amount from the account of the register: what comes in is positive. The package `pfm.register` translates this into postings, and the ledger decides whether an entry is correct.
- What was typed but not saved is kept as a draft, with the text of every field. Saving the entry removes the draft in the same step.
- The new-entry row is always at the bottom, whatever the sorting.
- The browser holds 300 rows at a time. Before the rows in sight come near the end of them, the next ones are loaded.
- One table shows the registers, the list of all entries and the recycle bin. It knows nothing about entries: what is typed, saved or loaded is decided outside of it.
- Column order, width and visibility are saved per account in the database, so they are part of the backup.

## 11. Speed

Measured on the development Mac with a deliberately large generated database: 200,000 transactions over 30 years, with 80,000 in one account.

| Action | Time |
|---|---|
| Open an average account register, 4,000 rows | 13 ms |
| Open the 80,000-row register | 90 ms |
| Search, filter or sort the 80,000-row register | 0.3 to 0.5 s |
| Search or sort all 200,000 transactions | 0.2 to 0.8 s |
| Balances of all 30 accounts | 67 ms |
| Expenses by category and year, all 30 years | 177 ms |

The first design was up to four times slower. It improved with a 64 MB cache and an index that contains the amounts, and both are now part of the design. Three connections to the database are enough: more are not faster, but each has its own cache. These are database times only. They were measured without the statistics that SQLite can collect about a database, because the application does not collect any. With them, SQLite sometimes chooses a much better way, which would hide a slow question.

On the screen, with the same 80,000 rows in the finished register:

| Action | Time |
|---|---|
| Open the register, until its last rows are drawn with their balances | 0.2 s |
| Open the application at this register | 0.5 s |
| Draw what a key changes: a letter, an arrow, another page | at most 0.03 s |
| Begin the next entry after Enter | 0.01 s |
| Show the saved entry with its balance | 0.3 s |

The application starts in less than a second. While nobody uses it, it needs about 90 MB of memory and practically no processor time.

## 12. Logs

Logs are kept locally and limited in size. They contain error codes and record numbers, never payees, amounts or account names.
