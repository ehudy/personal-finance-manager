# Changelog

All notable changes. Version numbers follow [semantic versioning](docs/RELEASING.md#1-version-numbers).

## 0.16.2 (28 December 2026)

Three corrections of the import from Quicken. If you want to bring your data from Quicken, use this version and not 0.16.1.

The import was compared with a small sample from a real Quicken 2004: every entry, balance and holding agreed. **It has not been verified yet with a complete history of many years.** The sample contained no split entries, dividends, stock splits, history of prices, closed accounts or Hebrew letters.

### Fixed

- Import from Quicken: a balance that was changed with "Update Balance" counted as income or an expense, also in a pension fund or another account that is valued by hand. There it is now a stated value, and the change counts as growth.
- Import from Quicken: the opening balance of an investment account that begins with nothing was listed as a problem, and the account began with its first purchase.
- Import from Quicken: a file that only brought the opening balance of an account that is already there was refused as "nothing new".

## 0.16.1 (27 December 2026)

The first public version.

### Added

- The project has the [MIT license](LICENSE).
- **Check for updates** knows where new versions are published: in the [releases of this project](https://github.com/ehudy/personal-finance-manager/releases).

### Changed

- The automated tests now also ran on Windows, on Linux and on a Mac with an Apple processor. The [README](README.md#supported-systems) says what this means, and what nobody has tried by hand yet.

### Fixed

- Windows: the package could not start, because a part of Python was missing in it.
- Windows: no shortcut was created if the name of a folder had letters of another language than Windows itself, for example Hebrew letters on an English Windows.
- Windows: `scripts\run.cmd` always reported success to the program that called it, even if the command had failed.
- Windows: an update or a restore that nobody could answer ended with a technical error instead of the explanation.

## 0.16.0 (27 December 2026)

Prepared for others: it finds new versions, protects your data from older ones, and has a guide for Windows. This version and all earlier ones were not published.

### Added

- Settings: **Check for updates** asks GitHub for the newest version, but only when you press the button. It shows what is new, links to the right file for your computer, and compares the downloaded file with the published checksum. Nothing about you is sent, and nothing is installed by itself. Without the internet it says so.
- A short guide for installing on Windows, with every warning that Windows may show. The package itself has still not been tried on Windows.
- Every package contains the guides, and a list of everything that was made by others, with the licenses.

### Changed

- The guide for returning to an older version, and for a damaged database, is now in `BACKUP_RESTORE.md`, section 7.

### Fixed

- The setup of an older version stopped the running newer one before it noticed that it cannot open its data. Now it changes nothing. If the older version could open the data, the setup asks first.
- Stopping by itself could begin in the same moment as a recurring transaction in the background. What had begun was still finished, but now it waits.

## 0.15.0 (26 December 2026)

Your data can come from Quicken, the application can begin again and stops by itself when nobody uses it, reports and investments are more convenient, and the help is inside of the application.

### Added

- Import from Quicken 2004 and similar versions, from QIF files: accounts with opening balances, categories, payees, entries with splits, transfers and their state, securities, purchases, sales, dividends, splits of shares, and prices. You see everything first, a complete backup is made, and a report compares every balance, every number of shares and the income and expenses of each year with Quicken. Whatever cannot be imported is listed with the reason.
- Settings: a danger zone with a button that deletes all data and begins again. It asks for the word RESET, and makes a complete backup first. Without that backup, nothing is deleted.
- The application stops by itself after 20 minutes in which nobody has used it, or after 10, 30 or 60 minutes, or never. One minute before, it asks whether you are still there. It never interrupts an import, a backup or another change.
- Help: the user guide is part of the application, by topic and with a search. It has step-by-step examples and a page with all keyboard shortcuts, and needs no connection.
- A question mark beside the title of every page, and in the larger windows, opens the help for it. Alt+H does the same.
- Every field for an amount has a small calculator with brackets. It opens with `=`, with a sign after the amount, or with its symbol.
- Investments: the commission of a purchase or sale can be paid by another account, also in another currency. The application calculates its value in the currency of the security and records the exchange rate.
- Investments: the application calculates the total, the price, the number of shares or the commission from the other three.
- Investments: a security can be marked as traded in whole shares only. A calculated or typed number of shares in a purchase is then whole.
- Reconciliation: if a difference remains, you can continue, record it with a reason, or let the application add an adjustment that you see and confirm first. Reports show adjustments apart from income and expenses.
- Reports: a report about payees, and one with all categories and subcategories. Both can be sorted, and subcategories can be hidden.
- Reports: income, expenses and cash flow also cumulative, as net income or net cash flow, and beside another period. The month that is not over yet is marked.
- Reports: two reference lines across the chart of income and expenses, which are your averages or your own amounts.
- Reports: comparison with other dates, and the period "Last quarter".
- Reports: the cash flow shows money in, money out and the net cash flow of each month.

### Changed

- The shortcut on Windows gets the icon of the application. This has not been tried on Windows yet.
- After a backup was restored, the application no longer opens a page for something that is not there any more.
- Demo: it has a balance adjustment, a difference that is only written down, purchases whose commission another account pays, and differences between the years. Reset the demo to get them.
- The first digit you type replaces a suggested amount, also after a click. A click into an amount that you have typed only puts the cursor there.
- Reconciliation: the page shows the previous reconciled balance, the closing date, the closing balance, the cleared balance and the remaining difference, and explains the steps.
- Reports: a month, quarter or year that is not over is compared with the same days of the one before.
- Reports: the buttons for files are called "Export to Excel" and "CSV", and the files name the chosen accounts, categories and other dates.

### Fixed

- An amount or category that was typed before the payee was replaced when the payee was changed a second time.

## 0.14.0 (25 December 2026)

Money moves between accounts and currencies, backups protect your data, investments have their own registers and results, pension funds get their value from your statements, every account can be compared with the statements of your bank, what comes again every month is entered by itself, budgets show whether your plans hold, and a dashboard and eleven reports answer where you stand.

### Added

- Standalone packages for macOS and Windows, which need no other program: an application to drag into the folder Applications, or a folder with a file "Set up". The packages for Windows and for Macs with an Apple processor have not been tried yet.
- A button in Settings that stops the application.
- A demo with an invented household: 19 accounts of all types in four currencies, two years of entries, investments, pension funds, budgets and recurring transactions. It has its own data and can never touch yours. A line above every page says that it is the demo, and a button brings back the original data.
- A dashboard as the first page: net worth, assets, debts, cash and investments, their course over a year, income and expenses, what needs your attention, the next recurring transactions, the expenses of this month beside those of the last one, and the latest entries.
- Eleven reports: net worth, balances of accounts, income and expenses, expenses by category, income by category, cash flow, comparison of years, budget and expenses, investments, gains and losses, and allocation of assets.
- Filters for dates, accounts, categories and currency, and a comparison with the time before or a year earlier.
- The report about your net worth explains its change to the last agora: income, expenses, gains, prices and exchange rates.
- Every sum of entries in a report opens these entries, and from there the account.
- Reports as Excel or CSV files, with exactly the numbers on the screen.
- Every report says what is missing: exchange rates, prices and stated values.
- "est." before every amount that contains an estimate, such as a security without a price, on every page and in every file.
- Budgets for each year: for all expenses together, for categories and for subcategories, monthly, quarterly or yearly, also with another amount for each period. If you like, what is left over moves to the next period.
- A warning when a budget is nearly used up, at 90 percent or another limit, and when more was spent than planned.
- Two years beside each other, and copying the budget of another year.
- Every number in a budget opens the entries it consists of.
- Recurring transactions: daily to yearly or in any other rhythm, with an end if you like, entered automatically or after your approval. What fell due while the application was closed is entered at the next start, never twice.
- Amounts that vary, such as an electricity bill, wait until you have typed the real amount.
- Single dates can be changed or skipped, and the whole plan can be paused, resumed or ended.
- "Make recurring ..." in the menu of every entry.
- Reconciliation: tick the entries that are on the statement of your bank or card until the difference is zero. You can stop at any time, and every completed statement stays in the history. A difference is only accepted with a reason, and never becomes an entry.
- The two sides of a transfer are reconciled separately, each with its own statement.
- A question before a reconciled entry is changed or deleted, which says whether its statement still fits. If not, the statement is marked until you have checked it again.
- The column "Clr" in every register shows which entries are ticked or reconciled, with a filter for it.
- Import of statements as CSV or Excel (.xlsx), in Hebrew or English. The columns are recognized and can be corrected, and are remembered for the next file.
- Each row of the file is compared with the register: what is already there is suggested, and what is missing can be added with its payee and category. Nothing is added or matched without you.
- The same file never adds anything twice, and two equal purchases on one day are both kept.
- A list of all imports. Each one can be undone.
- Investment accounts: purchases, sales, dividends, reinvested dividends, interest, fees, splits, and shares that are added, removed or moved between accounts. The cash is in the account itself or in a linked one.
- Tax withheld at source, and securities whose prices are quoted in agorot.
- Four ways to find the cost of sold shares: FIFO, LIFO, average cost and chosen purchases. The result is shown before saving.
- Correcting an old purchase lists every later sale whose gain changes, and saves only after you agree.
- The page Investments with holdings on any day, prices for all securities at once, and performance with a money-weighted yearly return. Whatever cannot be calculated is shown as unknown, with the reason.
- Pension funds, provident funds, Keren Hishtalmut and other assets: you state what the account was worth on a day, and only the difference from what was paid in counts as growth. Contributions are never counted twice, also if you enter one later.
- A mark wherever the value of such an account was never stated, or is older than 6 months. You can change this limit. All periods without a reliable value are listed.
- Backups on the page Backup / Restore: the complete database, or all data as readable text. Each one is read back and compared with your data before it counts.
- A complete backup can also be downloaded with the browser. Each backup in the list has a menu to restore or download it.
- A click into any date field opens a calendar. Typing works as before.
- A reminder after 10 new transactions, which only a checked backup resets.
- A backup folder of your choice, for example on a USB drive, with a warning if it is synchronized with a cloud service or on the same disk as your data.
- Restoring a backup, after a check and a preview beside your current data. A safety copy is kept.
- Files for double-clicking that back up and restore, also when the database is damaged and the application does not open.
- Exchanges: a transfer to an account in another currency has both amounts, and shows the rate that follows from them. Fees are further lines of the same entry.
- Purchases abroad, with the original amount and currency beside the amount that the bank charged.
- Exchange rates: typed, or downloaded from the Bank of Israel when you ask for it. A typed rate is never replaced. A rate older than 7 days is only used if you agree.
- Totals of all accounts in the base currency, with a sign wherever a rate is missing or old.
- A list of the entries without a rate, and a button that gives them the rates that are stored now.
- The base currency can be changed, after a preview and a safety copy, and changed back with identical values.
- A file for double-clicking that starts the latest development version with its own data.

### Changed

- The balance of an account is the one of today. Entries with a later date are marked in the register, which also shows the projected balance. Until now, they were already part of every balance.
- A checkmark and an X at the end of the row save or cancel what is typed. They replace the buttons below the register.
- The list of all entries has a row for new entries too, with a field for the account. In every register, this row now stands right below the last entry instead of at the bottom of the window.
- The accounts page shows the type of each account in its own column, and can be sorted and filtered by it.
- A fresher look: colors, buttons, fields, tables, dialogs and the sidebar. Everything is still in its place.
- A total is one amount in the base currency. Until now, it had one line for each currency.
- An entry in a foreign currency was always marked "rate missing". Entries of earlier versions get their rates with "Use the stored rates" in the settings.

## 0.3.0 (23 December 2026)

Enter transactions: income, expenses, splits, refunds and transfers, with the keyboard alone. Foreign currencies follow in the next version.

### Added

- The register of an account, with running balances and a row for the next entry at the bottom. It is made for the keyboard. Payees and categories are suggested while you type.
- A window for all details of an entry, in which its amount can be split between categories and accounts.
- Transfers between two accounts with the same currency.
- What was typed but not saved is kept, also when the browser is closed.
- Search, filters and sorting in every register. The running balances stay the same, whatever is hidden.
- Columns that can be moved, hidden and resized, remembered for each account.
- A list of all transactions, and a recycle bin from which they can be restored.

### Changed

- An account opens with its register. Its details are behind "Edit".
- The left and right arrow keys go from one button to the next in every question.
- After looking into another window, you go on typing where you were. Until now, the next key replaced an amount or a date.
- In windows narrower than 1152 pixels, the sidebar is behind the button "Menu", so that a register has enough space.

## 0.2.0 (22 December 2026)

Set up your household: accounts, categories and payees. Entering transactions follows in the next version.

### Added

- Accounts with predefined and own types and subtypes. The opening balance is a balanced entry in the ledger. Accounts can be favorites, and archived and reactivated.
- A sidebar with all accounts by type, their balances, and totals for each currency.
- Categories in two levels.
- Payees, which are recognized even if they are written a little differently, and can be merged.
- Deleting is refused while something uses the record, with a list of what it is.
- Dates and amounts can be typed in short forms, with the keys for dates known from Quicken.
- Forms that ask before they discard what was typed, and never overwrite a change from another tab.
- A settings page with the account types, a check of the data on request, and the details of the installation.
- A check of the accounting rules after every update of the database.
- A clear message if the disk becomes full while saving. Nothing is half saved.
- A user guide.

### Changed

- The application opens with the accounts. What the start page showed is now in the settings.

## 0.1.0 (22 December 2026)

The foundation. The application can be installed, started, stopped and updated. There is nothing to manage finances with yet.

### Added

- Setup, start, stop, status and update for macOS, Windows and Linux, through one shared launcher. Tested on macOS with an Intel processor so far.
- Updates with Git or from a newer archive. The database is copied and checked first, and a failed update returns to the previous version.
- A local server that only this computer can reach. It needs no login, but opens only through the shortcut.
- The first part of the database, with migrations that work on a copy and never touch the original if they fail.
- Protection against losing data by accident: if the database is not in its place, if a part of it was left behind, or if the disk is full, the application explains this and changes nothing.
- A start page with the version, the state of the database and the place of the data.
- Exact arithmetic for money, which refuses floating point.
- Tools for developers: a development server, all tests with one command, reproducible release archives, and a check that keeps financial files out of Git.
- A test configuration for GitHub. It is switched off.
- Guides for users and contributors.

### Changed

- The project is now a cross-platform, self-hosted application prepared for open-source release. macOS and Windows are equal.
