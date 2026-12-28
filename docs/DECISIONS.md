# Decisions

The reasons behind the design. Read this before changing how something works. Each entry gives the decision, the reason, and often what was rejected.

Numbers are never used again, because the code refers to them. Missing numbers were about the organization of the work.

**A1. Python 3.14 supplied by `uv`, on every system.** It installs without administrator rights, locks every package version, and includes a current SQLite. A Python that is already on the computer is never used, because its SQLite may have the bug in row 5.

**A2. TypeScript 5.9.3, not 7.** The code checker (`typescript-eslint`) does not yet accept TypeScript 7, and the tool that generates API types accepts only version 5. Upgrading later is simple.

**A3. Node.js 24, only for building the interface.** Users of a release never need it. If it is in the project's ignored folder `.tools/node`, the scripts use that one, so another version on the same computer stays untouched.

**A4. Only source code is in Git.** The finished interface and the packages are files of a release. An optional local branch `release` can hold versions with the built interface. Rejected: committing it to `main`, which mixes generated files with source.

**A5. Every transaction balances in each currency separately.** A currency exchange passes through an internal "currency exchange" account. The ledger is therefore exact without any exchange rate, and the base currency can change. Rejected: balancing only in the base currency, because a missing rate would block saving and every rate would introduce rounding.

**A6. Whole numbers instead of decimal text.** Money is stored in agorot or cents. SQLite can add whole numbers exactly and quickly, and strict tables refuse fractions. Rejected: decimal text, which SQLite cannot add without converting it to floating point.

**A7. Split lines are ledger postings.** There is no separate split table, so the two can never disagree.

**A8. Lots are a ledger too.** Each purchase, sale, split or transfer adds movements of quantity and cost. Holdings on any date are a sum. Rejected: changing lots in place, which loses history.

**A9. One server process and one writer at a time.** This suits a single user and SQLite, and rules out a whole class of errors.

**A10. The database also enforces the main rules.** Triggers refuse an unbalanced transaction even if the application has a bug. Tested: see [DATABASE_SCHEMA.md, section 8](DATABASE_SCHEMA.md#8-what-was-tested).

**A11. Simple whole-number identifiers, never reused.** Installations never share or merge data, so globally unique identifiers would add bulk without benefit.

**A12. No login, but a private session key.** The launcher opens the browser with a one-time key. Other users of the same computer cannot read the data by typing the address. The key is part of the address, behind the `#`, which a browser never sends. It works once and only for two minutes. On Linux, other users of the same computer can see for a moment how the browser was started, and with it the key. They could use it only if they were faster than the browser. Rejected: passing the key in a private file, because macOS and Windows do not show the address to other users, and some Linux browsers may not open files outside the user's visible folders.

**A13. Lot costs are kept in whole cents.** They always equal the ledger exactly. The cost per share is calculated for display and never stored.

**A14. One package for operating-system differences.** Folders, locks, background processes and shortcuts are in `pfm.system`. The rest of the code may not check which system it runs on, and a test enforces this.

**A15. Full disk flush on macOS.** On a Mac, SQLite's normal setting does not force the drive to write its own cache, so a power failure could lose a saved transaction. The `fullfsync` setting closes that gap. It has no effect on Windows and Linux.

**A16. Migrations run on a copy.** The database is copied, the copy is migrated and checked, and only then does it replace the original in one step. A failed migration never touches the original. Rejected: migrating in place and repairing afterwards.

**A17. npm, not pnpm.** npm comes with Node.js, so contributors need one tool less. Packages may not run their own install scripts.

**A18. The tests on GitHub are started by hand.** The workflow has no automatic trigger, so nothing runs until someone starts it or adds one. Releases are made on a Mac and uploaded by hand, because one person decides when that happens.

**A19. Startup problems are shown without a desktop framework.** They appear in the terminal, or as a page in the browser if there is no terminal.

**A20. The launcher uses only Python's standard library.** It can therefore replace the application's packages during an update, which Windows would refuse if they were in use.

**A21. Only the setup and an update install anything.** Starting the application checks that the installed packages belong to these files in this folder, and otherwise asks the user to run the setup again. Rejected: repairing silently at every start, because Windows cannot replace the Python that is running, and a start should not need the internet.

**A22. The launcher passes its settings on to every program it starts.** The server therefore always uses the data folder of the launcher that started it. Otherwise a program could quietly fall back to the standard folder, and a test could reach real data.

**A23. A failed update is undone by the launcher that began it.** It already runs, and it is known to work with the previous version. In return, what the launcher and the server say to each other may only be extended: see [DEVELOPMENT.md, section 6](DEVELOPMENT.md#6-changing-the-launcher).

**A24. When in doubt about the data, the application does not start.** It stops with an explanation if the database is not in its place, if a side file belongs to another database or was forgotten when moving, or if the disk is full. Rejected: beginning with an empty database, or letting SQLite combine whatever files it finds.

**A25. The opening balance exists only as an entry in the ledger.** An account has no columns for its opening date and amount. It points to its opening entry instead, and always has exactly one. Rejected: a date in the account as well, because two places could disagree.

**A26. An edit sends everything and the version it began with.** If the record changed in the meantime, for example in another tab, nothing is saved and the user is told. Rejected: the last one wins, which silently loses the other change.

**A27. When two names are the same.** Names of accounts, categories and payees are compared without capital letters, extra spaces, invisible characters, and differences between similar quotation marks and dashes. The last point matters for Hebrew, where the same name is written with different marks. The name is stored as it was typed.

**A28. What is fixed after first use.** The currency of an account, and whether it is a debt, an investment account or a normal one, can be corrected while the opening balance is its only entry. Afterwards it is fixed, because the existing entries depend on it. The same is true for a category that is income or expense. Names, comments and most other details can always be changed.

**A29. A merged payee stays known under its old name.** Otherwise the next bank statement or typed entry would create it again. The old name can be removed.

**A30. No colon in the name of a category.** "Food: Groceries" means a subcategory, in this application as in Quicken files. A colon inside a name would make this ambiguous.

**A31. Problems with the disk are explained while saving too.** If the disk is full or disconnected, the application says so, and that nothing was saved. The database saves a change completely or not at all. One case cannot be explained at once: if a drive is pulled out while the application is using it, the operating system may end the program. The page then says that the application is not running. Everything saved is intact, and the next start asks for the drive.

**A32. A dialog keeps the record as it was when it was opened.** If the record changes in another tab while a form is open, saving is refused (A26). Dialogs belong to the window and not to a row of a table, so what was typed is not lost when the row disappears.

**A33. Hidden accounts still count.** Archived accounts stay in every total, whether they are shown or not, and the amount of the hidden ones is shown separately. Rejected: leaving them out, because hiding something would then change the net worth.

**A34. The subcategories of an inactive category are inactive too.** They are hidden with it and not offered for new entries. Their own setting is kept for the day on which the main category becomes active again.

**A35. The browser remembers no financial details.** Addresses and page titles contain neither names nor amounts, because a browser keeps them in its history and may synchronize it with other devices. The browser is also asked not to remember what was typed, and not to send it to translation, spelling or writing services.

**A36. After every change, everything on the screen is loaded again.** This is simple and always right, also after a refused change. For the lists it takes a few milliseconds. The register loads only the rows it shows. One case needs care: an answer that was already on its way could be without the change, and TanStack Query keeps the first answer to a question. It is therefore asked for once more, and saving is finished only then.

**A37. Only finished areas appear in the navigation.** Nothing is shown that does not work yet.

**A38. Reloading or closing the page loses a half-typed account, category or payee.** Everywhere else the application asks before it discards something. Here only a dialog of the browser itself could ask, and those are never used. These forms are short and seldom used, so nothing more is planned for them. The register is different: a half-typed row is kept as a draft and offered again. The draft is stored with the other data and not in the browser, which should remember no financial details (A35).

**A39. The server accepts only complete records.** A change that leaves out a field is refused. Otherwise a mistake in the interface could empty a field without anyone noticing.

**A40. The register is built with TanStack Table and TanStack Virtual, and SQLite does the calculating.** A trial with 80,000 rows in the real application came first. TanStack Table manages the columns, TanStack Virtual shows only the rows in sight, and both work under the strict content policy. The trial also found a trap. When Python adds up the balances, one request takes 75 ms, but several at the same time block each other, and a quick jump to the first row took 16.8 seconds. When SQLite adds them up and returns only the visible rows, the same jump takes 0.1 seconds. Rejected: loading the whole register into the browser, and keeping calculated balances in memory, because two places could disagree.

**A41. A row of a register is one line of a transaction.** If a salary pays twice into the same pension fund, the register of the fund shows two rows, as the statement of the fund does. A line always stays with its account when the transaction is changed, because a later reconciliation refers to it.

**A42. An entry belongs to the account in whose register it was entered.** That account is its first line. The list of all entries shows the entry from there, and a split can only be changed as a whole, seen from there. A transfer can be changed on both sides, and still belongs to the first one. The database could hold entries without this order, so the integrity check looks for it.

**A45. A search consists of words, and every word must appear somewhere in the entry.** That can be a payee, one of its other names, a category, another account, a comment, a reference, a date or an amount, also in the lines of a split. `54` finds 54.00 to 54.99, and `54.90` only this amount. A date can be typed as `5/1/2026`, `05.01.26` or `05012026`, and also as a part: `5/1` finds the fifth of January of every year, and `1/2026` the whole month. An account in brackets, such as `[Savings]`, is found only as the other side of a transfer. Capital letters and the shape of quotation marks make no difference, in any alphabet. SQLite compares only English letters without regard to capitals, so the application translates the search into a pattern.

**A46. A new entry is saved in the background, a changed one while the user waits.** After Enter, the next row is ready at once, so even a fast typist never waits. If saving fails, the entry is kept and offered below the register, and a pencil in the sidebar shows in which account. A changed entry shows its mistakes in its own row, so the user stays there until it is saved. Keys that are pressed in this short time are kept, and take effect afterwards. The same happens with a key that leads to an older entry before the entries are loaded. If the change is refused, the keys are forgotten, because they were meant for another place.

**A47. The row for the next entry keeps its text while the user does something else.** An older entry can be looked up or corrected in between. The application asks only when something would really be lost: when a changed row is left, when another entry should take its place, or when the page is left.

**A48. In the list of all entries, an entry is changed in its window.** The rows belong to accounts with different currencies, and their columns can mean different things, such as "Withdrawal" and "Charge". Only the window shows all of this. Moving an entry to another account also happens there.

**A49. The columns of a register are stored with the data.** They are therefore part of the backup, and the same in every browser. Each account has its own. The list of all entries and the recycle bin forget changed columns when the page is left.

**A50. A new payee is created by saving, a new category only on request.** Payees are created while typing, because there are many, and a wrong one does little harm. A category that exists only because of a typing mistake would distort reports. It is therefore created with its own entry in the list of suggestions, which cannot be chosen by accident with Tab.

**A52. Two currencies always have one order, as banks quote them.** 1 USD = 3.65 ILS is stored, and never also the other way around, so two rates can never contradict each other. For the opposite direction, an amount is divided.

**A53. An exchange has both amounts, and the internal account "currency exchange" balances it.** Every currency adds up to zero by itself, as in [ACCOUNTING_RULES.md, section 4](ACCOUNTING_RULES.md#4-posting-rules-with-examples). If one of the two currencies is the base currency, the actual rate also values the fees of the entry. No stored rate is needed then.

**A54. Where the rate of an entry comes from.** First the one typed for this entry, then the one that it already has, then the newest stored one of the last 7 days. An older one is proposed, and only used after a click, which counts as typing it. Another date needs another rate. If a rate is stored later, existing entries get it only on request, and only those that have none.

**A55. Totals use the newest rate up to today.** Each balance is converted and rounded by itself, so a total is always the sum of what is shown. An account without a rate is left out of the total, and the total says so. An old rate is used and marked, because an old total helps more than none.

**A56. Changing the base currency records every rate that it uses.** Recorded rates are never deleted. Therefore changing back gives identical values.

**A57. The Bank of Israel is asked for all currencies that the application knows,** not only for those that you use. The request says nothing about you. On macOS, the certificates of the system are added to those of Python, whose list does not know the issuer of this site. The check of the certificate always stays on.

**A58. In a register, an exchange and a purchase abroad open in the window,** because a row has no place for the second amount. If one is typed in the row, Enter opens the window for the missing amount.

**A59. Only a checked backup is recorded.** A failed attempt leaves no record, so it cannot reset the reminder. The reminder counts posted transactions with a higher number than the last one in the backup, whatever their kind. After restoring, the backup itself is recorded in the restored data, so counting goes on from there.

**A60. The portable backup takes its tables from the database itself,** not from a list that someone must remember to extend. Two tables are left out: the version of the structure, which is in the description, and SQLite's own counters, which are there too. A test fails if a table is missing or has no example.

**A61. The backup folder belongs to the computer.** It is kept in `backup-folder.txt`, not in the database, because a restored backup must not bring the folder of another computer. Only the standard folder is created automatically. A missing drive is reported, and folders inside the application or its data are refused.

**A62. After a restore, every window has to be opened again,** except the one that restored. A window that still shows the old data could otherwise change a different record that happens to have the same number.

**A63. Restoring also works without the interface,** with files for double-clicking. A damaged database prevents the application from opening, and that is when a backup is needed most.

**A64. The balance of an account is the one of today.** Entries with a later date are not in it. The sidebar, the list of accounts, all totals and the preview of a backup show today's balance. The register shows both, and the running balance of a later entry is marked as projected.

**A65. In the list of all entries, a new entry is typed in the last row, as in a register.** This row stands right below the last entry. If there are more entries than fit into the window, it stays in sight at the bottom. If it always stood at the bottom, it would be hard to find in a large window. The row has a field for the account in addition. While a name is typed there, the best fitting account is already chosen, so an entry can never belong to another account than the one shown. Existing entries are still changed in the window (A48).

**A66. A downloaded backup counts when the page has received all of it.** The page calculates the checksum of what arrived and reports it. Whether the browser really stored the file, no page can know. The file is made and checked like every other backup, in the data folder, and deleted there at once.

**A67. The look is changed only in the shared styles,** so that every page stays consistent: colors, corners, distances, tables, fields, dialogs and the sidebar. Structure, order and keys are the same as before. The contrast of all texts is still tested.

**A69. Every change to a security goes through its whole history again.** The program calculates all purchases, sales, splits and transfers of the security from the first one on, and compares the result with what is stored. Sales keep the shares that they have taken. If anything later would change, the server refuses with a list of the changes. It saves only when the same request comes back with the confirmation of exactly this list. The same rule counts for deleting and restoring.

**A70. Cost counts until there is a price.** The list of accounts and the totals always have to show something, so a security without any price counts with its cost, marked by a small triangle. The pages about investments do not do this: there, the value is "unknown", with the reason.

**A71. The price of a purchase or sale is also a price of that day,** unless the user typed one for the same day. After a split, an older price is converted by its ratio.

**A72. What counts as a deposit for the return.** Money and shares that come into the investment accounts from outside. Purchases, sales, dividends, interest and fees in the account's own cash happen inside. With linked cash, a purchase is a deposit and a sale or dividend is a withdrawal, because the linked account is not part of the investment. A yearly rate is shown only from 365 days on.

**A73. Purchases, sales, dividends, interest and fees are typed in the row; the other actions open a window.** These need fields for which there is no column. An unsaved payment is still there after closing the browser, an unsaved investment transaction is not: the application asks before it is lost, but does not store it. This can follow later.

**A74. An investment account with linked cash has no payments of its own.** Otherwise its cash could be counted in two places.

**A75. An opening balance other than zero counts as the first stated value.** Whoever opens a pension fund with 100,000.00 on 1 January has stated what it was worth on that day. With an opening balance of zero, no value is known until the first one is stated, and everything before it is marked "no value stated yet".

**A76. A valuation stays at the end of its day.** It cannot be moved up or down, and a contribution of the same day, entered later, comes before it. There is one value for each account and day: a second one is refused, with the advice to change the first. The growth is shown before saving. If an earlier entry changes, the growth of the next stated value is calculated again in the same step, without a question, because the stated value and every later balance stay the same.

**A77. Which accounts can be reconciled.** All that have a balance of their own that a bank can confirm. An investment account with linked cash is reconciled through its linked account, and an account valued by hand always agrees with its last statement.

**A78. Ticks are saved at once.** They belong to the entry and not to the statement in progress, so they are still there if that statement is deleted. A statement has to end later than the last completed one. Entries from before its first day can be ticked too, because a payment often reaches the bank later. If the entries have changed in another window since the difference was shown, nothing is completed.

**A79. A difference is completed only with a reason, and never becomes an entry.** Both the difference and the reason stay visible in the history.

**A80. Every change to a reconciled entry asks first, and says what it means for the statement.** With another amount, date or account, or after deleting, the statement is marked "Check again", and the page lists what was different when it was completed. It is accepted as it is now, or corrected. With another payee, comment or category, it still fits. An entry that comes back from the recycle bin is not reconciled any more. Only the latest statement can be opened again, because the later ones begin with its balance.

**A81. The register has the narrow column "Clr" for the state of each entry.** It is shown unless you hide it, and it can be filtered. It stands behind the amounts, so the keys that lead to a field are the same as before.

**A82. A bank file is read, never guessed.** The columns are proposed from the headings, in Hebrew and in English, and the user sees every row as the application understands it. A date or an amount that cannot be read with certainty makes the row an error, which stays visible. Excel stores numbers with 15 digits, so more are never used. In a file with one column for money out and one for money in, a minus sign in the first one still means out. `.xls`, HTML and PDF files are refused, with the advice to save them as `.xlsx` or CSV. So no library for `.xls` files is needed.

**A83. A row is recognized by its account, date, amount, reference and text,** and by how many rows of the same file are equal. So the same file, or a longer one of the same bank, adds nothing twice, and two equal purchases on one day are both kept. If the entry of a row is deleted, the row is open again.

**A84. Suggestions need the same amount and at most 10 days between the dates.** One is called certain only if there is no other possibility for the row or for the entry, and at most 3 days. Even those are only accepted with a click. A match ticks the entry and changes nothing else. One row belongs to one entry.

**A85. Missing entries need a category, like all others.** The one that the payee had last is proposed. The text of the bank stays in the comment, and is remembered as another name of the payee if it contains no digits, because texts with numbers are usually different every time.

**A86. Undoing an import** moves the entries that it added to the recycle bin and frees the matched ones. It is refused if one of the added entries is already reconciled.

**A87. The file is sent within the page's usual request,** so all protections apply to it unchanged. Only these two addresses accept up to 8 MB; all others stay at 1 MB. The file itself is not stored, only its rows and its name.

**A88. The calendar opens with a click, never by itself.** It is below every date field, also in the rows of a register. The cursor stays in the field, so typing, the date keys and Enter work as before. With the keyboard, Alt and the arrow down open it. Weeks begin on Sunday.

**A90. Recurring transactions.**

- Each date has its own number, calculated from the schedule and the date. An entry is saved under this number. So the same date can never be entered twice, even if two programs try it at the same moment, or if the user corrects the entry first in its window.
- A plan that begins in the past enters nothing for the dates that have passed, unless the user asks for it. At most 400 of them are possible.
- An amount that varies switches to approval by itself. The user can switch back; the window then says that the estimate will be entered.
- For one date, the day, the amount and the comment can be changed. With several amounts (a split, or another currency), the entry window is used instead when the date is entered.
- "Pause" skips the dates that pass. "End" also skips what still waits, and is final. Deleting a schedule keeps its entries.
- What was entered automatically is shown above every page until the user has confirmed it. What waits is counted in the sidebar.
- The dates of the next 60 days are shown. Reminders begin 0 to 30 days before the date, 3 unless something else is chosen.
- Exchange rates of a planned entry are those of its day, never those of the day on which it was planned.

**A91. Budgets.**

- There is one budget for each year, in the base currency. If the base currency is changed later, its amounts are hidden and never compared with values in another currency.
- Every entry counts on its date, also if this date is still to come.
- An unused amount moves on only after its period has ended. It includes what had moved into that period, so it adds up over the year.
- The percentage is rounded down. "Nearly used up" begins at the limit and ends at exactly 100 percent. Any amount above is "More than planned", also if the percentage still shows 100.
- Whether the parts are more than the whole is compared over the longest of their periods. It is a warning, not an error.
- Expenses without a budget are listed below the plan. If only a subcategory has a budget, the rest of its category is listed there. So every expense is visible exactly once.
- Copying a budget to another year leaves out inactive categories and changes nothing that is already planned.
- Each number opens the entries it consists of. The reports use the same window.

**A92. Dashboard and reports.**

- The dashboard is the first page. It uses the same calculations as the reports, so both always agree.
- All eleven reports have the same form: figures, charts, tables, what is missing, and remarks. The server makes this form once. The page, the Excel file and the CSV file are only three ways to show it, so their numbers cannot differ.
- "Currency selection" means: everything in the base currency, or only what is kept in one currency, with its original amounts. Converting everything into a third currency would need rates that nobody confirmed. Changing the base currency remains possible.
- The choices are part of the page's address. They stay when another report is opened, after reloading, and with the button "back".
- A period that is not over ends today. A budget always covers whole years, because it was made for them.
- If a price is missing, the net worth contains the cost of the security, and says so. Zero would be further from the truth. Gains that need the price are "unknown".
- A reminder to reconcile appears when a statement is unfinished or was changed afterwards, or when the last one is older than 45 days and there are open entries. Accounts that were never reconciled are not mentioned.
- Recharts only draws. An amount becomes an ordinary number there, for its position on the screen and for nothing else. Every number that can be read comes as exact text from the server. The charts are hidden from screen readers, because the same numbers are in the tables.
- `react-is` was added because Recharts asks for it. Both are pinned and have the MIT license.
- The entries of a period are read and added up once by SQLite, for all months together. With 100,000 transactions, the dashboard takes 0.6 seconds and the slowest report 0.83 on a Mac with an Intel processor.
- The export gives texts that begin like a formula to Excel as text, so that a payee can never become a formula.
- An amount is called **estimated** if it contains a security at its cost because no price is known, an old price, an account whose value was never stated, or an old stated value. The limits for "old" are those in the settings. An old exchange rate is named, but does not make an amount an estimate, because rates have a remark of their own.
- "est." stands directly before each such amount: on the dashboard, in every report, in the list of accounts, in the sidebar and in the account. It also stands before each sum that contains one. Excel and CSV files have a column "Estimated" that names the columns concerned.

**A94. The demo mode.**

- The demo is a fourth environment, beside production, development and test. It uses what already kept those apart: a data folder, a backup folder and a port of its own, and a note in each database that says to which environment it belongs. So no new protection had to be invented. The demo refuses real data and real backups, and the real version refuses those of the demo.
- The invented household is written with the same functions as the entries of a user. Nothing is put into the tables directly. The only place that calls it is the creation of a database in the demo environment.
- It always ends today, so "this month", "upcoming" and "old" mean something on every day. The amounts are the same each time, except that they move with the date.
- A reset creates the original data beside the present one, and then exchanges both in a single step. There is no safety copy, because the data can be made again at any time.
- Backups of the demo are named `PFM-DEMO-...`, so that nobody confuses the files.
- One value is old on purpose, that of the car. It shows how estimates are marked.
- An account is converted into the base currency as a whole, on every page. Single securities are converted one by one. Their sum can therefore differ from the account by one agora, and the difference is shown as part of the cash.

**A95. Standalone packages.**

- A package is the released application plus the same Python that `uv` installs, with the same locked packages. No tool for making installers was added, and nothing in the application works differently. So what the tests prove for an ordinary installation also holds for a package.
- On a Mac it is an application on a disk image, to be dragged into the folder Applications. For Windows it is a ZIP file with a file "Set up", because an installer could not be tested without a Windows computer.
- All three packages are put together on a Mac, because nothing has to be compiled.
- The demo is a second small application, which only calls the first one. A package has no scripts that a user would find.
- The page **Settings** has a button that stops the application, for the same reason. It ends the server in the same way as the stop file.
- The applications for the Mac are signed without a certificate. A Mac can then see damage, but not who made them, so the owner of a Mac must allow a downloaded one once. A certificate from Apple costs 99 dollars a year.
- The tool refuses to make a package that contains the path of a folder of the developer.

**A98. Reports.**

- "Before" means the month, quarter or year before. If the present one is not over, only the same days are compared. Before this change, 25 days of December were compared with the 25 days before 1 December, which nobody expects.
- The views of a chart are part of the report that the server makes, so the interface needs nothing special for each report.
- The reference lines are averages of the complete months until the user types own amounts. Averages need no setting to be useful. Own amounts are kept in the base currency, for a month. They are not used when a report is limited to another currency.
- "Money in" and "money out" are counted by entry, not by category. Counted by category, a salary of 10,000 with 3,000 taxes would be 10,000 in and 3,000 out, although 7,000 arrived.
- The difference between income and expenses is called "Net income". The reports "Expenses by category" and "Income by category" stay as they are, beside the new report with both.
- The search for a payee is not in the address of the page, because browsers keep a history of addresses.

**A99. Reconciliation adjustments.** A difference that nobody can find may be balanced by an entry, but only when the user asks for it.

- It is an ordinary transaction against an internal account, and not a new kind of transaction. So registers, editing, the recycle bin, the warning for reconciled entries, exchange rates and backups work without anything special.
- The internal account makes it recognizable. It is not a category, because a category would count as income or expense, and could be renamed or merged.
- The server calculates the amount again and refuses if it is not the one that the user has seen.
- The existing adjustment of an account is changed before a second one is made. The needed amount is always calculated without it.
- A completed statement that must be checked again has no third choice. It is opened again first, because an adjustment changes its entries.

**A100. Commissions from another account.** The rules are in `INVESTMENT_RULES.md`, section 3.

- The transaction stores the account and what it paid. `commission_minor` stays the value in the currency of the security, so the cost, the methods and the gains work as before.
- The payment is a line of the same entry. It is marked as a commission, and never decides the exchange rate of the shares: 5 shekels against 1.37 dollars would give a rounded rate for thousands of dollars.
- In the base currency, the difference between the rate of the day and the real payment belongs to the cost of the shares, or to the gain of a sale.
- The rate from which one of the two amounts was calculated is recorded with the transaction. A later change keeps it, unless the date changes.
- Purchases and sales have this field. Reinvested dividends do not, because a broker takes their commission from the dividend.
- The amounts are typed in the window. The row of the register keeps the simple commission.

**A101. One of four values is calculated.** Shares, price, commission or total. The server calculates, as for every other result, and nothing is saved about which one it was.

- The total stays exact. A price or a number of shares is rounded to 8 decimals, and the difference to shares × price is shown.
- "Whole shares only" is a property of the security, and off for all existing ones. It limits purchases only, because splits and reinvested dividends leave fractions that must be sold somehow.

**A102. Suggested amounts and one's own.** The entry remembers whether its amount was filled in or typed. A click marks a suggested amount, so the next digit replaces it; a second click, a marked part or the arrow keys change it in place. A click into an amount that the user has typed only puts the cursor there. Tab marks both, as in every program. In other windows, everything counts as suggested that was not typed into that field, such as 0.00.

**A103. The calculator.** A small window at the field, written with exact fractions of whole numbers and without a new package. Only the result is rounded: two decimals, halves away from zero. `=`, `+`, `*` and `/` open it, because none of them can be part of an amount. A minus sign can, so it does not. It is offered wherever an amount of money is typed, but not in filters, and not for shares, prices and rates.

**A104. The help is the user guide.** `docs/USER_GUIDE.md` is built into the interface, so there is one text, always of the same version, and no connection is needed.

- A small reader understands what the guide uses: headings, paragraphs, lists, tables, code, bold and links. No package was added. A list inside of a list is not possible in the guide.
- A help button names a topic, or a heading in it, such as `reconciliation#when-a-difference-remains`. A test compares all of them with the guide, so a changed heading is noticed.
- Tables whose first heading begins with "Key in" or "Key on" also appear on the page "Keyboard shortcuts".
- What is typed into the search is not in the address, because browsers keep a history of addresses.

**A105. The demo shows every function.** Its story has one statement with an adjustment, one with a difference that is only written down, and an open one that ends 3.20 apart. Two purchases have a commission from another account, one of them in another currency. In the last twelve months the supermarket costs more and restaurants less, so that comparisons show something. A demo that exists already stays as it is until it is reset.

**A106. Beginning again.** The danger zone in Settings replaces the database by a new, empty one.

- First a complete backup is written into the backup folder and read back, as with the button "Back up now". If that fails, nothing changes. A safety copy with the reason `reset` follows when nobody can write any more, so it also has what another page saved in between.
- The new database is built beside the old one and takes its place in one step, as when restoring a backup. Every other open page is disconnected.
- RESET is also checked by the server.
- The chosen backup folder stays, because it belongs to the computer and not to the data. The backups in it stay as well.
- The new database has the ten predefined account types, the currencies and the usual settings. There are no predefined categories: a new installation has none.
- The demo keeps its own button, which brings back the demo data. Each installation has its own database, so a reset can only reach its own.

**A107. Stopping by itself.** After 20 minutes without use, or 10, 30, 60 or never, as a preference in the database.

- Use is what a person does. The pages report the keyboard, the mouse and the wheel, at once and then every 30 seconds at most. Every request that changes something counts too. Requests that only read do not count, because pages also send them by themselves.
- The server decides, in a thread that looks every two seconds. It never stops while a request is answered or the database is in use, so an import, export, backup, restore or a recurring transaction is finished first. A long request counts until its end.
- It ends in the same way as with the button "Stop the application".
- The time in which the computer sleeps does not count. Otherwise the application would end at the moment in which the user comes back.
- Each page asks how much time is left, rarely at first and every five seconds near the end. From one minute on, it shows a question above every other window, without closing one. While it is shown, only its button counts. If another page is used, it disappears.
- `PFM_STOP_AFTER_SECONDS` sets a shorter time to try it, and 0 for never. The version with real data ignores it.

**A108. The import from Quicken plans first, and then does exactly that.** It is built from the published QIF format and fictional files. The first file of a real Quicken 2004 has shown what had to be refined: see A109. Longer ones may show more.

- The files are read in the memory of the application, and nothing is kept between the steps. The page sends them again together with the choices of the user.
- The plan says for every record what will become of it. The preview shows the plan and has a checksum. The import makes the plan again, and refuses if the checksum is another one, because then the user has not seen what would happen.
- Before the import, a complete backup is made and checked. Then everything is written in one database transaction, only through the accounting engine. At the end, the accounting rules are checked, and a violation takes everything back.
- To undo an import, the backup from before is restored. Taking back single entries would be a second way with rules of its own, for something that is done once.
- The report is kept with the import (migration 0014), because later changes must not alter what it said. It also remembers which account became which, so that renamed accounts are recognized the next time.

**A109. What records of Quicken become.**

- **Transfers** stand in both accounts. The two sides find each other by accounts, day and amount, also if one side is a part of a split, or the sum of several parts. In different currencies, they are paired by size if there are equally many. What finds no partner is still entered, and listed. If the other account is imported later, its side is recognized.
- **Accounts that begin later here:** a transfer from before the opening date counts against opening balances, because the opening balance already contains it. Entries of the account itself from before that date are left out and listed.
- **Nothing is balanced.** Adjustments that Quicken contains stay adjustments. For an account of the kind "value from statements", they become stated values. The import adds none of its own.
- **"Update Balance"** of Quicken 2004 writes an entry with the payee "Balance Adjustment" and a category that the user had to choose, and not an adjustment. In an account of the kind "value from statements" it becomes a stated value too, because growth is never income here (A75). The category goes into the comment. In other accounts it stays an ordinary entry, because there it usually means money that was spent.
- **A stated value** is what the register of Quicken says at the end of the day. A later import adds the new ones, and never changes a value that is there for the same day.
- **An investment account that begins with nothing** has an opening balance without any amount in Quicken 2004. It is read as zero. Any other record without an amount is listed.
- **No category** becomes the category "No category in Quicken", so that these entries can be found and corrected. Categories below the second level are joined, "B - C". Classes go into the comment.
- **Actions with an X** (such as BuyX) become a transfer and the action itself, both in the cash of the investment account. So both registers look as in Quicken.
- **A split** of shares counts for all accounts, as here every security has one history. Quicken writes how many new shares there are for ten old ones. The preview shows the ratio.
- **Shares without a known cost** are left out, unless the user chooses a cost of zero. A cost is never invented.
- **Not supported** are returns of capital, short selling and stock options. They are listed, and the report shows the difference that they cause.
- **Reconciled entries** of an account belong to one completed statement with the balance that they add up to. Entries that were only cleared are only marked.
- **Liabilities** become accounts of a new type "Loans and other debts", if there is none that fits.

**A110. Importing again.** Every record has a fingerprint of the account, the day, the amount and the texts. Equal records are counted, so two equal purchases stay two, and a second import adds only what is new. If only the texts have changed in Quicken, the record is recognized by its day and amount, left as it is here, and listed. An entry that the user has typed with the same day and amount is not doubled, unless the user wants it.

**A111. The size and the time of an import.** All files together may have 20 MB. A trial with 27,500 entries and 32,500 prices took 2 minutes and 21 seconds on a Mac with an Intel processor, and most of it is the usual check of every entry. For something that is done once, this is accepted. During this time, other changes are refused with the usual message, and the application does not stop by itself.

**A112. Looking for a new version.** Only a button does it, and it only looks.

- The server asks the public interface of GitHub for the newest release. The page itself may not connect to other sites, so the content policy stays as strict as it is.
- The question names the project and nothing else, not even the installed version. The comparison happens here.
- The right file is found by its name. A Mac with an Apple processor is recognized also when the application runs in the translated mode for Intel programs.
- The page compares a downloaded file with the checksum that GitHub calculated when it was uploaded. This finds an incomplete or exchanged download. It does not prove who made the file: only a signature with a paid certificate could.
- Rejected: downloading or installing by itself. A program that replaces itself is hard to do safely on both systems, and the user should decide.

**A113. An older version never touches newer data.** The setup of an older package compares the structure of the database with the migrations that it knows, before it stops the running application. If the structure is unknown, it refuses. If only the version is newer, it asks. Until then, the refusal came after the newer version had already been stopped.

**A114. The commit check also refuses the path of the home folder of this computer,** because it usually contains a person's name.

**A115. The notices about the work of others are generated** from the lock files and the installed packages, and a check compares them. The texts for the parts of Python come from its documentation. Every package contains the file.

**A116. The MIT license.** Everybody may use, change and share the application, also in closed products. The maintainer prefers the widest use over the duty to publish changes, which GPL-3.0 and AGPL-3.0 would bring. All parts made by others may be passed on together with it.
