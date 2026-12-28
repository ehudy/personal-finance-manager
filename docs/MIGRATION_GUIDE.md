# Moving from Quicken 2004

**Status: the import is built, and tested with invented files and one small export of a real Quicken 2004.** In that one, every entry, balance and holding agreed with Quicken after three corrections. It has not seen a history of many years yet, so expect that something has to be corrected after the first try. How to use it is in the [user guide](USER_GUIDE.md#16-importing-from-quicken).

Keep using Quicken until every balance and holding has been verified in the new application.

## 1. The files that are needed

Quicken's own data file (`.QDF` with its neighbors) cannot be read by other programs. Quicken can write everything into a text file in the format **QIF**. That is what the import reads.

Do all of this on the same day, on the computer with Quicken.

| | What | Suggested name | Why |
|---|---|---|---|
| 1 | A backup of Quicken, made with Quicken: **File > Backup** | | So that nothing can happen to the original |
| 2 | One QIF file with **all accounts** and all lists, over all dates | `quicken-all.QIF` | The import itself |
| 3 | Only if number 2 does not work: one QIF file for each account | `quicken-NAME.QIF` | The import, in pieces |
| 4 | Report: the balance of **every account** on that day | `balances` | To compare |
| 5 | Report: the **number of shares** of every security in every account on that day | `holdings` | To compare |
| 6 | Report: income and expenses by category, for **each year** | `categories-2024` and so on | To compare |

### Number 2: the QIF file

1. Choose **File > Export > QIF File**.
2. **QIF File to Export to:** choose a folder that is not synchronized, and the name `quicken-all.QIF`.
3. **Quicken Account to Export from:** choose **All Accounts**. It is at the beginning of the list.
4. **Include Transactions in Dates:** from a day before your first entry, for example 1/1/1980, until today.
5. **Include in Export:** tick **Transactions**, **Account List**, **Category List** and **Security Lists**. Security Lists also contains the history of prices. Tick **Memorized Payees** too if you see it. Do not tick the choice for Macintosh.
6. Press **OK** and wait, also if the window seems to hang. Several minutes are possible.

**Before you do this:** a security without a symbol may be left out of the prices. In the list of securities, give each one any symbol, if it has none.

**To check the file:** it should not be empty, and you can open it with Notepad. The first lines begin with `!`. Do not save it in Notepad, because that can change its letters.

### Number 3: if Quicken hangs

At least one user of Quicken 2004 reported that exporting hung every time. Then:

1. Close Quicken, open it again and try once more, with a folder directly on the disk `C:`.
2. Otherwise export each account by itself: the same window, but one account under "Quicken Account to Export from", with **Transactions** and **Account List**. Include closed and hidden accounts.
3. Once, for any account, export only **Category List** and **Security Lists**, without Transactions, as `quicken-lists.QIF`.

### Numbers 4 to 6: the reports

| Report | Where it is in Quicken | Setting |
|---|---|---|
| Balances | Reports, "Account Balances" or "Net Worth" | The day of the export, all accounts, also hidden ones |
| Shares | Reports, "Portfolio Value", or the page Investing | The day of the export, all accounts, with the number of shares |
| Categories | Reports, "Itemized Categories" or "Income/Expense by Category" | One calendar year each, all accounts |

Print each report **to a file** if you can (tab-delimited or text). Otherwise a PDF or a photo of the screen is enough, because they are only for comparing.

### How sure this is

The names of the fields come from [Quicken's help](https://info.quicken.com/win/export-data-from-quicken), which describes later versions. A user of Quicken 2004 XG described an export of all accounts. Your window may look different.

One small export of Quicken 2004 Deluxe has confirmed this:

- All accounts, transactions, categories and securities can be exported into one file. A file of a single account also contains all the lists.
- The dates in the file have the month first, as in 3/25'26, also if Quicken shows the day first. The import finds that out by itself if one day is later than the 12th.
- The currency of an account is in no file.
- The securities had no symbols, and the file contained no history of prices. The import then uses the prices of purchases and sales.

This export contained no splits, dividends, stock splits, memos, closed accounts or Hebrew letters. These parts are tested only with invented files.

### What to do with the files

**Send them to nobody, and never add them to a copy of this project.** They contain your complete finances. Put them in a folder of their own that is not synchronized, for example `Quicken export` in your user folder.

Then try the import in the [demo or in an empty installation](USER_GUIDE.md#16-importing-from-quicken), not beside data that you need. The files are only read, never changed.

**If something is wrong,** note what the preview or the report says under "To look at" and "Good to know". For correcting the import, the kind of record is enough, such as "BuyX without a price". No names or amounts are needed.

**Two questions that the files do not answer:** the currency of each account that is not in shekels, and sometimes whether Quicken shows a date like 3/4/2004 as 3 April or as 4 March.

## 2. What the QIF format lacks

| Missing or unclear | What the import does |
|---|---|
| The currency of an account | Asks you, once for all accounts, and for each one that is different |
| Exchange rates | Uses the rates that the application knows for that day. Values without a rate are marked until you download or type it. |
| Which lots a sale used | Applies the cost method of the account, which is FIFO at first. You can choose others for each sale. |
| Whether 03/04 is 3 April or 4 March | Finds it out from dates such as 03/25. If there are none, it shows examples and asks. |
| Text encoding, important for Hebrew | Finds it out, and shows samples so that you can correct it |
| Categories deeper than two levels | Joins the deeper levels into the subcategory name |
| Classes | Adds them to the comment |
| Whether an entry comes from "Update Balance" | Recognizes the payee "Balance Adjustment". In an account that is valued by hand it becomes a stated value, in any other one an ordinary entry. |
| Prices in agorot | Recognizes them from shares, price and amount |

## 3. Investment actions

| In the QIF file | Becomes |
|---|---|
| Buy, Sell | Purchase, sale |
| Div | Dividend |
| IntInc, MiscExp, MargInt | Interest or a fee of the security, or income or an expense if it names none |
| ReinvDiv, ReinvInt, ReinvLg, ReinvMd, ReinvSh | Reinvestment. The comment says which kind it was. |
| CGLong, CGMid, CGShort, MiscInc | Income |
| ShrsIn, ShrsOut | Shares added or removed. A pair that fits becomes a transfer between accounts and keeps its cost. |
| StkSplit | Split. Quicken writes the new shares for ten old ones. The preview shows the ratio. |
| XIn, XOut, ContribX, WithdrwX | Transfer |
| The same with an X at the end, such as BuyX | The action, and a transfer from or to the other account |
| RtrnCap | Not imported, and listed. It needs a decision if it appears. |
| ShtSell, CvrShrt, Grant, Vest, Exercise, Expire | Not supported, and listed |
| Reminder | Has no effect, and is listed |

## 4. How the import works

1. Choose all files together. They are only read.
2. Check what was found. You decide which account each one becomes, with its type and currency. Nothing is saved yet.
3. Press **Import**. A complete backup is made and checked. Then everything is saved, or nothing is.
4. Read the report. If something is wrong, go back to before the import with one button, and try again.

**Transfers** appear in both accounts of a Quicken export. They are joined into one transaction. If the second account is imported months later, its side is recognized and not added again.

**Accounts without history.** You can import some accounts in full and start others from an opening balance. A transfer dated before the other account's opening date is posted against opening balances, because that opening balance already contains it. The original account name is kept in the comment.

**Nothing is hidden.** Records that cannot be imported are listed with the file, the line and the reason. The application never adds an adjustment to make a balance fit.

**Original information.** Every record is kept exactly as exported, even if you rename a payee later.

More about each rule is in the [decisions A108 to A111](DECISIONS.md).

## 5. Verification report

The report compares the result with the files:

- the balance of every account,
- the number of shares of every security in every account,
- the totals of income and expenses per year,
- the number of transactions per account.

Every difference is marked, with the reason as far as it is known. **The files only show what Quicken has exported.** So also compare the report with numbers 4 to 6 of section 1. The migration is finished when there are no differences, or when you accept the explanation for each one.
