# User guide

For version 0.15.0. With it you set up your household, bring your data from Quicken, enter transactions in several currencies, keep investments and pension funds, compare your accounts with the statements of your bank, plan budgets and read reports.

**Keep using Quicken beside it for now.** So far, the import has read invented files and one small export of a real Quicken 2004, but no history of many years. Rely on this application alone when all balances agree with Quicken.

**To look around first, start the demo:** see [section 21](#21-the-demo).

## 1. The screen

The sidebar on the left contains the areas of the application, and below them your accounts with their balances: first the favorites, then all accounts by type, at the end the total. In a narrow window, the button "Menu" opens it.

The first page is the [dashboard](#19-dashboard). Open the application with its shortcut. To work in two windows, use the shortcut twice. A copied address, or a link opened in a new tab, does not work: this protects your data.

Every row in a table ends with a button with three dots. It shows everything that can be done with this row.

Totals are in your base currency, which is the shekel unless you change it. A small triangle beside a total says that an exchange rate is missing or old: see [section 9](#9-currencies-and-exchange-rates).

### Help

**Help** in the sidebar shows this guide by topic, with a search. The question mark beside the title of a page opens the help for this page in a window, so nothing that you have typed is lost. Some windows have one too. The guide is a part of the application and needs no connection.

| Key on every page | Action |
|---|---|
| Alt+H | Open the help for this page |
| Tab, then Enter, on the first page | Skip the sidebar |
| Esc | Close a window. If you have typed something, the application asks first. |

## 2. Accounts

Create one account for each bank account, credit card, cash wallet, deposit or pension fund: choose **Accounts**, then **New account**.

| Field | Meaning |
|---|---|
| Name | In any language, but different from your other accounts |
| Type and subtype | Where the account appears, and how it is kept: see [section 3](#3-account-types) |
| Currency | The account is kept in this currency |
| Opening date | The first day on which you keep the account here |
| Opening balance | The balance at the start of that day |
| Financial institution, reference, comments | For your own information |
| Show in the favorites | Shows the account also at the top of the sidebar |

**A debt has a minus sign,** here and everywhere in the application:

| Example | Opening balance |
|---|---|
| 5,000 in the bank | `5000` |
| A bank account that is overdrawn by 300 | `-300` |
| A credit card on which you owe 420 | `-420` |

The page shows every account in its own row, with its type. A click on a heading sorts, and the list above the table shows only one type, with its total.

**Edit** corrects everything, including the opening date and balance. When an account has other entries, its currency can no longer be changed, and only similar types can be chosen.

**Archive** is for an account that you no longer use. Nothing is deleted, and it still counts in every total. "Show archived accounts" decides whether you see it. While it is hidden, its amount appears under "Archived, hidden", so that a total can always be explained. "Reactivate" makes it a normal account again.

**Delete** works only for an account that has nothing but its opening balance. Otherwise the application lists what uses the account.

## 3. Account types

The types are in **Settings**. You can rename them, add your own, and give each one subtypes, such as "Checking" and "Business". A type or subtype that you do not need can be hidden from new accounts.

Two things describe a type. They can no longer be changed once there are accounts of this type.

| What it is | Examples |
|---|---|
| Something you own | Bank account, cash, deposit, pension fund, apartment |
| Something you owe | Credit card, mortgage |

| How it is kept | For |
|---|---|
| Entries | Bank accounts, cash, savings, deposits, credit cards |
| Entries and securities | Accounts with shares, bonds or investment funds. See [section 12](#12-investments). |
| Value from statements | Pension funds, provident funds, Keren Hishtalmut, property. You enter the value whenever you receive a statement. See [section 13](#13-pension-funds-and-other-assets). |

## 4. Categories

A category says what money was spent on, or where it came from. There are two levels, for example "Food" with the subcategories "Groceries" and "Restaurants".

- To add a subcategory, choose "Add a subcategory ..." in the menu of its main category.
- The same name may appear under different main categories. A name cannot contain a colon, because "Food: Groceries" means a subcategory.
- "Deactivate" is for a category that you no longer use. Its entries stay, but it is not offered for new ones. The subcategories of an inactive category are hidden with it.
- Only a category without entries and subcategories can be deleted.

## 5. Payees

A payee is a shop, a company or a person that you pay, or that pays you. You do not have to create payees in advance: a new name in a register becomes a new payee.

- **Similar names are recognized.** "Corner Shop" and " corner  shop " are the same payee. Capital letters, extra spaces and different kinds of quotation marks and dashes do not matter.
- **Merge** two payees if one exists twice, for example "Corner Shop" and "Corner Shop Ltd". All entries move to the payee that you choose, which can also be an inactive one. The old name becomes another name of it, so it is still recognized. This cannot be undone.
- **Edit** also shows these other names. If you remove one, no entry changes.

## 6. Dates, amounts and keys

You can type a date in a short form. All of these are 5 January 2026:

`5/1/2026`, `05.01.26`, `05012026`, and in 2026 also `5-1`

Or click into the field: a calendar opens below it. The arrows beside the month go to other months and years. You can go on typing while it is open. With the keyboard, Alt+Arrow down opens it, the up and down arrows then go through the weeks, and Esc closes it.

| Key in a date field | Goes to |
|---|---|
| + and - | The next or previous day |
| T | Today |
| M and H | The first and last day of the month |
| Y and R | The first and last day of the year |

Press M, H, Y or R again for the previous or next month or year. The keys also work while a Hebrew keyboard is switched on.

Amounts have a point before the decimals: `1234.5` and `1,234.50` are the same. You can paste an amount with its currency sign, or with the minus sign at the end, as some banks write it. Refused are an amount that could be read in two ways, such as `1,23`, two amounts in one field, and the sign of another currency than the one of the account.

### The calculator

Every field for an amount has a small calculator. Type `=` in the field, or go on with a sign: `120+35.5*2` opens it at the plus sign, and nothing you type is lost. With the mouse, click the calculator symbol that appears at the field. It can add, subtract, multiply and divide, also with brackets.

| Key in the calculator | Action |
|---|---|
| + - * / ( ) and digits | Write the calculation. Multiplication comes before addition. |
| = | Show the result, and go on with it |
| Enter, or "Use result" | Put the result into the field |
| Esc, or "Cancel" | Close it. The amount stays as it was. |

It calculates exactly and rounds only the result, to two decimals. Then it says so. A half is rounded away from zero: `0.125` becomes `0.13`.

### Keys in a window

| Key in a window | Action |
|---|---|
| Tab, Shift+Tab | Next or previous field |
| Enter | Save. In a comment, it begins a new line. |
| Esc | Close. If you have typed something, the application asks first. |

**Reloading or closing the page loses what you have typed in a window but not saved,** because the application cannot ask you there. Only transactions are kept: see [section 7](#unsaved-work).

When you open another area, Tab continues with its content and not with the long sidebar. On the first page, press Tab once and then Enter to do the same.

In a question such as "Delete the entry?", the left and right arrow keys go from one button to the next, and Enter presses the chosen one. The first button never changes anything.

In Safari, Tab reaches buttons only after you switch on "Press Tab to highlight each item on a webpage" in its settings, under "Advanced". The arrow keys in a question work without this setting.

If the same record was changed in another tab in the meantime, nothing is overwritten. The application tells you, and you can start again with the current data.

## 7. Entering transactions

Choose an account in the sidebar. Its register shows all entries in the order of their dates, each with the balance after it. Right below the last entry is always an empty row for the next one, and you can click into any of its cells:

```text
Date        Ref    Payee         Category            Comment   Withdrawal     Deposit     Balance
03/01/2026  1041   Corner Shop   Split                             350.00                4,650.00
05/01/2026                       [Bank B]            Savings     1,000.00                3,650.00
10/01/2026         Employer      Split                                      14,200.00   17,850.00
----------  -----  ------------  ------------------  --------  ----------  ----------  ----------
11/01/2026         the next entry
```

1. The cursor is already there, with today's date.
2. Type the first letters of the payee. When you accept a suggestion with Tab or Enter, the category and the amount of the last entry with this payee are filled in. You can change everything: the first digit you type replaces a suggested amount, also after a click. Click a second time, or use the arrow keys, to change only a part of it. An amount that you have typed yourself is never replaced.
3. Type a few letters of the category. If it does not exist yet, choose "New category ..." at the end of the list.
4. Type the amount under "Withdrawal" or "Deposit". On credit cards, these are "Charge" and "Payment".
5. Press Enter, or the checkmark at the end of the row. The entry is saved, the balance is updated, and the next row is ready with the same date. The X, or Esc, cancels it.

The checkmark and the X appear as soon as you have typed something.

If something is missing or wrong, the reason appears below the register, and the cursor goes to the field.

### Entries with a later date

You can already enter payments of the coming weeks. They have a light blue background below a dashed line, and their balances are in italics, because they are only projected. Above the register you see **Balance today**, without them, and **Projected**, with all of them and the date of the last one. The sidebar and all totals show the balance of today.

### Transfers

To move money to another account, type its name instead of a category. Accounts are written in brackets, for example `[Bank B]`. Both registers show the transfer at once, and you can change it in both of them.

**The payment of a credit card** is such a transfer, from the bank account to `[Visa]`. It is not an expense: the purchases on the card already were.

If the other account has another currency, see [section 9](#9-currencies-and-exchange-rates).

### Splits

If one payment is for several things, press Ctrl+S or choose "Split / details ...". A window opens in which every line has a category or an account, a comment and an amount. "Remaining" shows what is not divided yet. One line may stay without an amount: it gets the rest. The entry can only be saved when nothing remains.

A line can also have a minus sign. A salary of 20,000, of which 14,200 arrive in the bank:

| Deposit 14,200.00 | Amount |
|---|---|
| Salary | `20000` |
| Taxes | `-3000` |
| [Pension fund] | `-2800` |

### Changing and deleting

Go to an entry with the arrow keys or with a click. Then just type, or press Enter, or click a second time. Enter saves the change, and Esc cancels it. You can change entries of any age: all later balances are corrected at once. A split opens in its window, where you can also move an entry to another account. You never have to wait for the application: whatever you type while a change is being saved takes effect right afterwards.

A right-click, or the three dots at the end of a row, shows everything that can be done with it:

- **Duplicate** puts the same entry into the last row, with the date that is there. Nothing is saved until you press Enter.
- **Move up** and **Move down within the day** change the order of entries with the same date. Usually it is the order in which you entered them.
- **Show in ...** opens the register of the other account at the same entry.
- **Delete** moves the entry to the recycle bin. If it is a transfer, it disappears from both registers.

The opening balance is changed in the window of the account, which opens with Enter.

### Unsaved work

- If you go to another page while an entry is half typed, the application asks: save, discard, or keep editing.
- If you close the page or the browser, or if saving fails, the entry is kept. It is offered below the register when you come back, and a small pencil in the sidebar shows in which account.

### Keys

On a Mac, use Cmd where a table says Ctrl, and Option where it says Alt. The keys for dates are in [section 6](#6-dates-amounts-and-keys).

| Key in a register | Action |
|---|---|
| Tab, Shift+Tab | Next or previous field |
| Enter | Save the row. In a suggestion: accept it |
| Esc | Close the suggestions. Otherwise: cancel the changes |
| Arrow keys, Page Up, Page Down, Home, End | Move around the table |
| Enter, F2, or just type | Change the selected cell |
| Alt+Down in a field | Show all suggestions |
| Ctrl+Home, Ctrl+End | First or last entry |
| Alt+N | Go to the row for the next entry |
| Ctrl+S | Open the window with all details, for example for splits |
| Ctrl+D | Delete, after confirmation |
| Ctrl+F | Search |
| Shift+F10 or the menu key | Everything that can be done with the row |

With the keyboard on a heading, Ctrl and an arrow move the column, and Shift and an arrow change its width.

## 8. Finding transactions

**Search** finds entries that contain every word that you type: in the payee, the category, the other account, the comment, the reference, the date or the amount. `shop food 54` finds an entry of 54.90 for food in a shop. For a date you can type a part of it: `5/1` finds the fifth of January of every year, and `1/2026` the whole month. `[Savings]` with brackets finds only transfers with this account. Enter goes from the search to the entries, and Esc ends the search.

**Filter** opens a bar for dates, a payee, a category or account, amounts, only withdrawals or only deposits, and entries without an exchange rate. A main category includes its subcategories. Closing the bar ends the filter, so nothing is ever hidden without a visible reason.

While you search or filter, the number of entries and their sum are shown below the register. **The balance of a row never changes by that.** It always counts every entry of the account.

**A click on a heading** sorts by this column, a second click turns the order around, and a third one brings back the usual order. The row for the next entry stays at the bottom.

**Columns** can be moved with the mouse, and made wider or narrower at their right edge. The button behind the last heading shows or hides them, for example the currency. The application remembers this for each account.

**Transactions** in the sidebar shows the entries of all accounts, the latest first. Its last row is for a new entry too, with a field for the account: type the first letters of its name. **New entry** opens the window with all details instead. An existing entry always opens in its window.

**The recycle bin** keeps deleted entries. They count in no balance. "Restore" brings an entry back to where it was. "Delete for good" and "Empty the recycle bin" cannot be undone.

## 9. Currencies and exchange rates

Every account has its own currency. An entry has the currency of its account, and the application also keeps its value in the base currency.

### Exchanging money

Type the other account as in any transfer, and the amount of this account. When you press Enter, a window asks for the amount in the other currency. Type both amounts from the receipt of the bank. The rate follows from them and is shown below. If you do not know the second amount yet, the application offers an estimate.

A fee is another line. 1,000.00 USD become 3,650.00 ILS, and the bank keeps 12.00 ILS:

| In the shekel account: Deposit 3,638.00 | Amount | In the other currency |
|---|---|---|
| [Dollar account] | `3650` | `1000` USD |
| Bank fees | `-12` | |

### Purchases abroad

You paid 50.00 EUR, and the bank charged 205.00 ILS on your card. Enter the 205.00 as usual, press Ctrl+S, choose EUR under "Paid in", and type `50`. The balance uses what the bank charged. The original amount can be found with the search.

### Accounts in a foreign currency

The value of such an entry needs an exchange rate. The application uses the newest stored one, up to 7 days old. In the window of the entry (Ctrl+S) you see which one it is, and can type another. An older rate is only used if you press "Use". Without any rate you can still save, and the entry is marked "missing".

An entry never changes its rate by itself, also not if you store another one later.

### Where rates come from

In **Settings**, under "Exchange rates":

- **New rate** stores a rate that you type.
- **Get rates** downloads the official rates of the Bank of Israel for the days that you choose. It uses the internet only when you press the button, and sends nothing about you or your data. Rates that you typed are never replaced.
- If entries have no rate, a yellow box says how many, and for which days. **Get the missing rates** downloads them, **Use the stored rates** gives them to the entries, and **Show the entries** lists them.

**The base currency** can be changed at the top of the settings. You see first which rates are missing for it. Amounts and rates of your entries stay as they are, so you can change back at any time.

## 10. Settings and your data

**Settings** shows the installed version, the place of your data, and the last safety copy. One is made before every update, before the base currency is changed and before a backup is restored.

**Check my data now** examines the database and the accounting rules, for example that every entry balances. The same check runs whenever an update changes the database. It changes nothing.

### New versions

Press **Check for updates** in **Settings**. The application then asks GitHub, where new versions are published, for the newest one. It never does this by itself, and it sends nothing about you or your data. Without the internet it says so, and everything else goes on working.

If there is a newer version, the page shows what to do:

1. Make a backup.
2. Download the file. The link leads to the right one for your computer.
3. Choose the downloaded file under "The downloaded file". The application compares it with the published checksum, on your computer. If it says that this is not the published file, do not open it.
4. Install it in the same way as the first time: see [INSTALLATION.md](INSTALLATION.md).

The application never downloads or installs anything by itself. The new version stops the old one, makes a safety copy of your data and checks it, and only then changes the database. Your accounts, entries and settings are kept. If an older version is opened by mistake, it changes nothing and says so.

### When the application stops

Closing the page does not stop the application at once. It stops by itself when nobody has used it for 20 minutes. In **Settings**, "Stop when nobody uses it" changes this to 10, 30 or 60 minutes, or to never.

Only the keyboard and the mouse count, in all open pages together. One minute before the end, a window asks whether you are still there. Press "Continue working", and the time begins again. An import, a backup or another change that is running is always finished first. What you were typing into a register is kept, and offered again the next time.

To continue later, open the application in the same way as always. **Settings** also has a button that stops it at once. Other ways are in [INSTALLATION.md, section 4](INSTALLATION.md#4-daily-use).

### Beginning again

At the end of **Settings**, the danger zone has the button "Reset all data ...". It deletes everything: accounts, transactions, investments, categories, payees, budgets, recurring transactions, reconciliations, exchange rates, imports, unsaved entries and settings. Afterwards the application is as after its installation. This is useful after trying it out, or to repeat an import from Quicken.

1. Press "Reset all data ..." and read what will be deleted.
2. Type RESET in capital letters and press "Delete all data".
3. The application makes a complete backup and checks it. If this fails, for example because the drive with the backups is not connected, nothing is deleted.
4. The page opens again without any data, and says where the backup is.

**To take it back,** restore this backup on the page **Backup / Restore**. Your files with backups are never deleted. Other installations on this computer, such as the demo, have data of their own and are not concerned.

## 11. Backups

After 10 new entries, a line above every page reminds you of a backup. **Back up now** makes one. **Remind me later** hides the line until the next start or 10 more entries. The number beside **Backup / Restore** in the sidebar is how many entries are in no backup.

**Where backups go** is shown on the page **Backup / Restore**. Press "Change ..." to choose a USB drive. On the same disk as your data, a backup does not help if the disk fails.

**Download backup** brings the same complete backup into the downloads of your browser instead of the backup folder. Move it to a safe place from there.

**Portable backup** contains the same data as text that other programs can read too. The complete backup is the usual one.

**To go back to a backup,** open the menu with three dots beside it and choose "Restore ...", or press "Choose another file ...". The same menu has "Download" for a copy. You see what is in it beside your current data. Nothing changes until you press "Replace my data". Everything entered after the backup is then gone, but a safety copy is kept.

A backup is not encrypted. Keep it as safe as your bank papers. More, also about a new computer and a damaged database, is in [BACKUP_RESTORE.md](BACKUP_RESTORE.md).

## 12. Investments

Create an account of the type **Investment accounts** for each broker. **Cash** says where its money is:

- **Kept in this account:** purchases and sales change the cash balance of this account.
- **In another account:** purchases are paid from your bank account, and sales go there. The investment account then only has securities, so nothing is counted twice.

The sidebar shows the value of the account: its cash and its securities.

### Entering

In the register, type the date, then the action, such as **Buy**. After that, the row has fields for the security, the number of shares, the price and the commission. Enter saves. Without an action, the row is an ordinary payment, for example a deposit from your bank.

- A new security is created with "New security ..." in the list below the field. Choose there whether its prices are in shekels or **in agorot**, as in Tel Aviv.
- **Sell, Dividend and Interest** work in the same row. Tax that the broker has withheld is typed in the window: press the button below the register.
- **Reinvest dividend, Add shares, Remove shares, Transfer shares and Split** open the window at once.
- The window shows the result before you save: the money, the cost, the gain, and the shares before and after.
- The window opens with **New transaction** on the page Investments, or with the button below the register. It has more fields than the row, such as those of the next two sections.

### Calculating one value from the others

Shares, price, commission and total belong together. Choose behind **Calculate** which one follows from the other three. It gets a grey field, and changes whenever you change one of the others.

| You know | Calculate |
|---|---|
| Shares, price and commission | Total. This is the usual choice. |
| What was charged in all, shares and commission | Price |
| How much you want to spend, price and commission | Shares |
| What was charged in all, shares and price | Commission |

**Example:** your bank charged 3,517.00 for 100 shares, of which 5.00 were the commission. Choose **Price**, type 100 shares, a commission of 5 and a total of 3517. The price is 35.12, or 3,512 if this security is quoted in agorot.

- For a sale, the total is what remains after the commission.
- If a rounded price leads to a slightly different amount, the window shows the difference. The total stays as you typed it.
- If a security can only be bought in whole shares, tick this in its details. Then the number of shares is rounded down, and you see what is left over.

### A commission that another account pays

Your broker takes dollars for the shares, but the commission is charged to your shekel account:

1. Fill in the purchase as usual, but leave **Commission** empty.
2. Choose your bank account in **Commission paid from**.
3. Type what the bank charged in **Commission in ILS**. The application calculates what that is in dollars, with the exchange rate of the day, and shows it in the field **Commission**.

You can also type the commission in dollars, and the shekels are calculated. If you know both, type both.

Everything is one entry: the shares, the money from the broker, and the commission from the bank. In the register of the bank, it says "Commission: Buy 10 [Broker]". The commission is a part of what the shares cost, so it is not an expense in the reports and is never counted twice.

### Which shares are sold

The cost method decides from which purchases the sold shares are taken. It is chosen in the settings, for one account, or for one sale:

| Method | What it takes |
|---|---|
| First in, first out (FIFO) | The oldest shares. This is the usual one. |
| Last in, first out (LIFO) | The newest shares |
| Average cost | Every share gets the average cost of all. The shares that stay keep it for good. |
| Chosen purchases | You type how many are taken from each purchase |

A saved sale keeps its shares, also if you change the setting later.

**If you correct an old purchase,** later sales can get another gain. The application lists these changes first, and saves only if you agree. If a sale would become impossible, it is refused.

### Prices, values and results

Prices are not downloaded. Press **Prices** on the page **Investments** and type those of all your securities at once. The price of each purchase and sale is stored by itself.

- **Holdings** shows what you hold on any day, its cost, value and gain. A click on a security shows its purchases.
- **Performance** shows what you have earned in a period, and the yearly return. It is **money-weighted**: the steady yearly rate that explains your deposits, your withdrawals and the value at the end.
- **Securities** has all securities and their prices.

If a price or an exchange rate is missing, the result is "unknown", and a yellow box says why. A price older than 30 days has a small triangle. You can change this limit in the settings.

## 13. Pension funds and other assets

This is for everything whose value you know from a statement or an estimate: pension funds, provident funds, Keren Hishtalmut, an apartment, a car. Create an account of one of these types. The opening balance is what it was worth on the first day. If you do not know that, leave it at zero.

- **Contributions and withdrawals** are entered as transfers, from your bank account or as a line of your salary. What your employer pays directly into the fund can be entered in the register of the fund, with an income category.
- **State the value:** press this button, and type the date and the value of the statement. Before you save, the window shows which part of the difference is growth.

You do not have to state old values. If you later enter a contribution that you had forgotten, the stated value stays the same, and only the growth is calculated again. Growth is not income, and appears in no category.

**Values** shows all stated values with what was paid in and the growth. It also lists the periods without a reliable value: before the first one, and from 6 months after the last one. An account whose value is older than that has a small triangle, because it is only an estimate. You can change this limit in the settings, for example to 12 months for an apartment.

## 14. Reconciliation

Reconciling means comparing an account with the statement of your bank or card, so that you know that nothing is missing, entered twice or mistyped.

1. Open **Reconciliation** and press **New statement** beside the account.
2. Type the **closing date** of the statement and its **closing balance**. The first day and the previous reconciled balance are already there, because they continue the previous statement. A debt has a minus sign, as everywhere.
3. Tick every entry that is on the statement, with a click or with the space bar. The arrow keys go from one entry to the next.
4. When the **remaining difference** is zero, press **Complete**.

Every tick is saved at once, so you can stop and continue on another day. If an entry is missing, add it with **New entry**. To correct one, double-click it.

The figures above the entries belong together:

| Figure | Meaning |
|---|---|
| Previous reconciled balance | Where the statement begins: the closing balance of the one before |
| Statement closing date | The last day of the statement. Later entries are not in the list |
| Statement closing balance | What the bank says |
| Cleared transaction balance | The previous balance and all ticked entries |
| Remaining difference | What is still missing between the last two |

**An example.** The last statement ended with 5,000.00, and the new one ends with 4,750.00. You tick a purchase of 50.00: the cleared balance is 4,950.00, and the difference is -200.00. You tick the payment of 200.00 as well: the difference is 0.00, and you press **Complete**.

### When a difference remains

Look for its amount first. A missing entry has exactly this amount, and an entry in the wrong direction half of it. If the difference can be divided by 9, two digits were probably swapped. If you press **Complete** with a difference, you choose how to go on:

- **Continue reconciliation** goes back to the entries.
- **Complete with a documented discrepancy** records the difference with your reason. No entry is added, so the register and the bank still differ.
- **Create a balance adjustment and complete** adds an entry for the difference. You see it first, write the reason, and confirm it. Its date is the closing date, and its category is "Reconciliation adjustment".

An adjustment is a real entry in the register, linked to its statement. Reports show it in a line of its own, never as income or expense. If you find the real reason later, give the adjustment the right category, and it becomes an ordinary entry. Or open the statement again, tick the missing entry, and press **Complete**: the application then offers to change the adjustment, or to remove it. There are never two adjustments for the same difference.

**A transfer has two sides**, and each one is on the statement of its own account. So you tick it twice, once in each account.

The column **Clr** of the register has one check mark for a ticked entry, and two for a reconciled one. With **Filter**, you find the entries that are still open.

### Changing something afterwards

Before a reconciled entry is changed or deleted, the application asks. If the amount, the date or the account changes, the statement is marked "Check again", and its page lists what has changed. Correct the entry, or press **Accept the changes**. Another payee, category or comment does not matter to the statement.

The last statement of an account can be opened again.

## 15. Importing a statement

Download the transactions from the website of your bank or card as CSV or as Excel (`.xlsx`). Then open **Import / Export** and press **Import a statement**.

**First, the columns.** Choose the account and the file. The application proposes what each column means, and shows below how it understands every row. Compare the number of transactions and the totals with your statement. If something is wrong, choose other columns. If you give these settings a name, they are used by themselves for the next file with the same headings.

**Then, the rows.** After **Continue**, every row is in one of these lists:

| List | What you do |
|---|---|
| Could not be read | Nothing of it was imported. Enter these rows yourself, or import the file again with other columns. |
| Probably already in the register | **Match**, if the entry beside the row is the same. This ticks the entry for the reconciliation, and changes nothing else. One button accepts all those for which only one entry fits. |
| Not in the register yet | Check the payee and choose a category, or an account in brackets for a transfer. Then press **Add**, or Enter. The next time, the application knows the payee by the text of the bank. |
| Only in the register | Entries of the same days that the bank does not mention. Perhaps they come with the next statement, or were entered twice. |
| Done | Everything that you have decided. A match can be taken back. |

The button with three dots has more: find another entry, all details (for splits and other currencies), or ignore the row.

Nothing is added twice if you import the same file again, or a longer one that contains the same days. Two equal purchases on one day stay two.

**The best order for a month:** begin the statement under **Reconciliation**, press **Compare with a file of the bank**, decide about the rows, and return with **Go to the statement**. The matched and added entries are already ticked.

**Undo the import** moves the entries that it added to the recycle bin. Your file is never changed, and the application keeps only its rows and its name.

An old Excel file (`.xls`) has to be opened in Excel and saved as `.xlsx` first. Some banks name a web page `.xls`: this needs the same step.

## 16. Importing from Quicken

This takes over what you have in Quicken 2004 or a similar version: accounts with their opening balances, categories, payees, entries with splits and transfers, what was cleared and reconciled, securities, purchases, sales, dividends, stock splits and prices.

**To try it first,** start the [demo](#21-the-demo) and use the fictional file `backend/tests/fixtures/fictional_quicken_household.qif` of the source code.

### Exporting from Quicken

1. Make a backup in Quicken with **File > Backup**.
2. Choose **File > Export > QIF File**.
3. Choose **All Accounts**, and dates from before your first entry until today.
4. Tick **Transactions**, **Account List**, **Category List** and **Security Lists**.
5. If Quicken hangs, export one account after the other, and the lists once.

Quicken's own data file (`.QDF`) cannot be read. More about the export, and which reports help with comparing, is in [MIGRATION_GUIDE.md](MIGRATION_GUIDE.md).

### Checking what was found

Open **Import / Export** and press **Import from Quicken**. Choose all the files together. The page now shows what they contain, and nothing is saved yet:

| Part | What you do |
|---|---|
| How the files are read | Say whether the day or the month comes first, if the dates do not show it. If Hebrew looks wrong, choose the texts that look right. Choose the currency of the accounts, because QIF files do not contain it. |
| Accounts | Each account of Quicken becomes a new one, or belongs to one that you have already. Correct the type and the currency where necessary. |
| What will be imported | Compare the numbers with Quicken, and open the lists of records, categories and securities. |
| To look at | Records that cannot be imported, with the reason. Nothing is left out without being listed here. |

### After the import

Before the import, a complete backup is made. Then everything is saved, or nothing if something goes wrong. Many years of entries take a few minutes.

The report compares every balance, every number of shares, and the income and expenses of every year with the files. **Compare them with Quicken itself too, and keep using Quicken until both agree.** You find the report again under **Import / Export**.

- **Transfers** stand in both accounts of Quicken. Here, they become one entry.
- **Equal entries** on one day stay two. Importing the same file again, or a longer one, adds only what is new.
- **Entries that you have typed yourself** are not doubled: a record of the same day and amount is left out, and listed.
- **Adjustments** that you made in Quicken stay adjustments. The import never adds one of its own.
- **Update Balance:** if you used it in Quicken for an account that is valued by hand, such as a pension fund, each update becomes a stated value. The change counts as growth, and neither as income nor as an expense. The category from Quicken is in the comment. In any other account it stays an ordinary entry with its category.
- **Entries without a category** get the category "No category in Quicken".
- **Reconciled entries** stay reconciled, through one statement that contains all of them.

**To undo the import,** open its report and press **Go back to before the import**. This restores the backup from before. To begin completely new, use [Beginning again](#beginning-again). Afterwards, the same files can be imported again.

## 17. Recurring transactions

Rent, salary, insurance, a monthly transfer to savings: whatever comes again needs to be typed only once. Open **Recurring transactions** and press **New recurring transaction**. Or open the menu of an entry in a register and choose **Make recurring ...**: everything is already filled in.

The window has the same fields as an entry, so splits and transfers are possible too. Below them:

| Field | Meaning |
|---|---|
| Repeats | From daily to yearly, or "Custom", for example every 10 days. A payment on the 31st falls on the last day of shorter months. |
| Ends | Never, on a date, or after a number of times |
| Amount | "Always the same", or "Varies": then the amount is an estimate, and you enter the real one each time |
| On its date | "Enter it automatically", or "Wait for my approval" |
| Remind me | From this day on, the date is highlighted under "Coming" |

Below, you see the next dates. If the first date is in the past, you can choose whether the dates since then are entered as well.

**On the date**, an automatic transaction is entered in the register. If the application was closed, this happens at the next start, with the right date, also for several months at once. A line above the page then tells you, until you press **OK, I have seen it**.

**What needs your approval** waits on the page, and the sidebar shows how many there are. Press **Enter**. For an amount that varies, a window opens in which you type the real one. A date that waits is not a transaction, and changes no balance.

**One date can be different.** Its menu under "Coming" has **Change this date ...** for another day, amount or comment, and **Skip**. All other dates stay as they are.

**Pause** in the lower table stops everything until you choose **Resume**. The dates in between are skipped. **End ...** is final. **Delete ...** removes the plan. In all cases, the entries that were already made stay.

## 18. Budgets

A budget says how much you want to spend, and the application compares it with your entries. Open **Budgets**. Below "Expenses without a budget", you see where your money went. Press **Plan ...** beside a category, or **New budget** at the top.

| Field | Meaning |
|---|---|
| For | A category, a subcategory, or all expenses together. A category contains its subcategories. |
| Period | Monthly, quarterly or yearly. The amount is for one period. |
| Another amount for each month | For example, more for heating in winter |
| What is left over is added ... | What you did not spend is available in the next period of the same year. What you spent too much is not taken away. |

The table shows the month that you choose at the top, or the quarter or year that contains it. "Available" includes what was left over from before. On the right, you see the whole year. Click a number to see its entries, or a name to see all periods.

**What counts:** every expense on its date. A refund lowers the sum. Transfers between your accounts, card payments and purchases of securities are not expenses.

**Warnings:** from 90 percent on, the bar is orange, and above 100 percent it is red. The number beside "Budgets" in the sidebar says how many budgets of the current period this concerns. Another limit can be set in the menu at the top, under **Warnings ...**. A triangle beside a name means that the budgets of its subcategories are more than its own.

**Next year:** choose the year at the top and press **Copy from another year ...**. Every year has its own budget, so changes never affect the years before.

**Compare years** shows what was planned and spent in two years, for every category.

## 19. Dashboard

The first page shows how you stand today:

- **At the top:** your net worth and how it changed this month, and what it consists of. A click on a name opens the report about it.
- **Two charts:** the net worth, and income and expenses, of the last 12 months. Point at them to see the amounts.
- **Needs your attention:** recurring transactions that wait for you, budgets that are nearly or completely used up, accounts that were not reconciled for more than 45 days, and new entries that are in no backup. A click brings you there.
- **Upcoming transactions, expenses of this month beside the last one, and recent transactions.** Click an amount to see its entries.

The buttons at the top lead to what you do most often. **New entry** opens a window for a transaction in any account.

If an exchange rate, a price or a stated value is missing, a yellow box says which one. The numbers are then not complete.

**est.** before an amount means "estimated". It contains a security whose price is missing or old, or an account whose value was never stated or long ago. Without any price, a security counts with its cost. The same mark stands in the reports, in the list of accounts and in the sidebar. In Excel and CSV files, the column "Estimated" names the amounts concerned.

## 20. Reports

Open **Reports** and choose one at the top:

| Report | What it answers |
|---|---|
| Net worth | How much do I have, and why did it change? |
| Balances of accounts | How much is in each account, in its own currency and in shekels? |
| Income and expenses | What came in and what went out, by month or year, and what was left? |
| Categories | All categories with their subcategories, income and expenses on one page |
| Expenses by category | Where did my money go? |
| Income by category | Where did it come from? |
| Payees | How much did I pay to each shop, company or person, and what came from them? |
| Cash flow | Why is there more or less money in my bank accounts? This includes card payments and transfers to investments. |
| Comparison of years | How does this year differ from the years before? |
| Budget and expenses | Did my plans hold? |
| Investments | What are they worth, and what did they earn? |
| Gains and losses | What did I gain by selling, and what would I gain today? |
| Allocation of assets | How is my wealth divided? |

**Choices.** Above each report are the choices that it follows. They stay when you open another one.

- **Period:** for example "This month", "Last 12 months" or "Everything", or "Other dates" with a first and a last day.
- **Steps:** whether each row is a month, a quarter or a year.
- **Accounts and categories:** one, several or all. A category contains its subcategories.
- **Currency:** everything in your base currency, or only what is kept in one currency, in its original amounts.
- **Comparison:** with the month, quarter or year before, with the same period last year, or with other dates. If the present month is not over, it is compared with the same days of the month before.
- **Search a payee:** in the report "Payees", only the names that contain what you type.

**The chart.** Some reports have several views, chosen with the buttons above the chart:

- **By month:** the amounts of each month, quarter or year.
- **Cumulative:** everything added up since the first day of the report. This shows whether you are ahead of last year.
- **Net income** or **Net cash flow:** what was left in each month. Blue is above zero, orange below.
- **Comparison:** the present period beside the other one, if you compare.

Point at the chart to see the exact amounts. The month that is not over yet has a gray background, and "(so far)" in the table.

**Reference lines.** Two lines across the chart of income and expenses show which months were better or worse than usual. At first, they are your average income and your average expenses in the complete months of the report. With **Reference lines ...** you type your own amounts for a month, for example the income you count on and the most you want to spend, or you hide the lines.

**Sorting.** In "Categories" and "Payees", a click on a heading sorts by this column, and another one turns the order around. The arrow before a category hides or shows its subcategories.

**Income or cash flow?** "Income and expenses" says what you earned and spent, also with a card that is paid next month. "Cash flow" says what came into your bank accounts and what left them. A payment for a card or for shares is money out, but no expense. A transfer between two of your bank accounts is neither money in nor money out.

**The entries behind a number.** An amount with a dotted line below it can be clicked. A window lists the entries, with the same total. The name of the account leads to the entry in its register.

**What is missing.** A yellow box above the numbers lists missing exchange rates, prices and values. "unknown" means that a number cannot be calculated without them. Below the report you find remarks, for example about old prices.

**Files.** **Export to Excel** and **CSV** at the right save the report with your choices, where your browser keeps its downloads. The numbers are the same as on the page. In Excel, they are real numbers and dates that you can calculate with, and the first lines say which period, accounts and categories were chosen. These files are not protected: they contain your financial data, so keep them in a safe place.

How everything is calculated is described in the [accounting rules](ACCOUNTING_RULES.md#13-reports).

## 21. The demo

The demo is the complete application with an invented household. You can change, delete and try everything in it. A violet line above every page says that you are in the demo. Your real data is in another folder, and the demo cannot open it.

**To start it,** double-click `demo.command` in `scripts/macos`, or `demo.cmd` in `scripts\windows`. In the development version, both are in `scripts/dev`. The first start takes about half a minute, because two years of entries are made.

**To begin again,** press "Reset the demo ..." in the violet line. Everything that you changed in the demo is then gone.

| To see | Look here |
|---|---|
| Net worth, reminders, what comes next | Dashboard |
| Salary with taxes and pension in one entry | Harbor Bank, "Bluebird Software", on the first of each month |
| Entries with a later date, projected balance | Harbor Bank, at the end of the register |
| Purchases abroad and refunds | Family Card and Online Card |
| A transfer between two currencies | Harbor Bank, "Bought at the bank" |
| Purchases, sales, a split, dividends | Cedar Brokerage. Its cash is in the account itself |
| Investments that are paid from a bank account | Olive Securities |
| Values that you state yourself | Horizon Pension and Apartment |
| An estimate | Family Car: its last value is old, so "est." stands before it |
| Waiting for your approval, automatic, paused | Recurring transactions |
| Spent too much, or too little | Budgets. Choose other months and the year before |
| A statement that is not finished | Reconciliation, Family Card. Tick everything: 3.20 remain, and you choose what to do |
| A balance adjustment | Reconciliation, Rainy Day Savings, its last statement. The entry is also in the register |
| A difference that is only written down | Reconciliation, Harbor Bank Dollars |
| A commission in shekels for shares in dollars | Harbor Bank, search for "World Shares": the bank took 24 shekels for a purchase of Cedar Brokerage |
| A commission from another dollar account | Harbor Bank Dollars, search for "Maple Dividend" |
| One year beside the other | Reports, Categories, choose "With the same period last year": more for the supermarket, less for restaurants |
| Whom you pay the most | Reports, Payees, with a click on the heading "Expenses" |
| Everything added up during the year | Reports, Income and expenses, "Cumulative" |

**To see what happens without a price,** add a security under Investments, Securities. Then enter "Add shares" for it in Cedar Brokerage. The application values it at its cost and marks every sum that contains it with "est.", until you enter a price.

## 22. Examples, step by step

### A salary with taxes and pension

You earn 20,000.00. After 3,000.00 of taxes and 2,800.00 for your pension, 14,200.00 arrive in the bank.

1. Open the register of your bank account, and type the date and your employer.
2. Type `14200` under **Deposit**, and press Ctrl+S.
3. Write three lines: Salary `20000`, Taxes `-3000`, and [Pension fund] `-2800`.
4. "Remaining" shows 0.00. Press **Save**.

Next month, choose the same employer: all lines come again, and you only correct what has changed. If the salary is always the same, choose **Make recurring ...** in the menu of the entry.

### A card, from the purchase to the payment

1. Enter every purchase in the register of the card, on the day on which you bought something, with its category.
2. On the day on which the bank pays the card, enter the payment in the register of the bank. Instead of a category, choose the card in brackets, such as `[Visa]`.
3. Reconcile the card with its statement.

The reports count each purchase once, on its own day. The payment is only a transfer, and appears only in the report "Cash flow".

### Adding up a receipt

You bought food for 84.90 and 23.50, returned a bottle for 1.20, and share the bill with a friend.

1. Click into **Withdrawal** and type `=`. The calculator opens.
2. Type `(84.9+23.5-1.2)/2`. It shows 53.60.
3. Press Enter. The result is in the field, and another Enter saves the row.

### A bank statement that does not agree

The bank says 4,750.00, all entries are ticked, and 3.20 are missing.

1. Look for an entry of 3.20, and for one of 1.60 in the wrong direction.
2. If you do not find it, press **Complete** and choose **Create a balance adjustment and complete**.
3. Write why, for example "Unknown fee", look at the entry that will be made, and confirm it.
4. When you find the reason later, open the adjustment in the register and give it the right category.

More is in [When a difference remains](#when-a-difference-remains).

### Shares in dollars, with a commission in shekels

You buy 10 shares at 98.40 USD from your account at the broker. Your bank charges 12.00 ILS for it.

1. Open **Investments** and press **New transaction**. Choose **Buy**, the account of the broker and the security.
2. Type 10 shares and a price of 98.4.
3. Choose your bank account in **Commission paid from**, and type `12` in **Commission in ILS**.
4. Below, you see what each account pays: 984.00 USD at the broker, and 12.00 ILS at the bank. Press **Save**.

If you know the total and not the price, choose **Price** behind **Calculate**, and type the total.

### An insurance that is paid once a year

1. Open **Budgets** and press **New budget**. Choose the category, the period **Yearly** and the amount.
2. Open **Recurring transactions**, press **New recurring transaction**, and choose yearly there too. With **Remind me**, you see it some days before.
3. The register shows the payment when it is entered, and the budget how much of the year is used up.

### What did we spend at one shop, and was it more than last year?

1. Open **Reports** and choose **Payees**.
2. Choose the period "This year", and the comparison with the same period last year.
3. Type the name of the shop in the search field.
4. Click its amount to see the entries.

For whole categories, choose **Categories** instead, and for the course of the year **Income and expenses** with the view **Cumulative**.
