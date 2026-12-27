# Accounting rules

This document is the reference for every calculation outside investments. For those, see [INVESTMENT_RULES.md](INVESTMENT_RULES.md).

## 1. Principles

1. You enter one line. The application writes all the ledger entries behind it.
2. Every transaction balances to zero in every currency, or it is not saved.
3. A balance is always a sum of postings. No balance can be typed over.
4. A transaction is saved completely or not at all.
5. Nothing is assumed silently. If a rate, price or valuation is missing, the application says so.

## 2. Debit and credit

Each posting has one signed amount. Debit is positive and credit is negative.

| Class | Increases with | Examples |
|---|---|---|
| Asset | Debit (+) | Bank, cash, investments, pension |
| Liability | Credit (-) | Credit cards, other debts |
| Equity | Credit (-) | Opening balances |
| Income | Credit (-) | Salary, dividends |
| Expense | Debit (+) | Groceries, bank fees |

The interface never shows the words debit and credit. A debt appears as a negative balance everywhere, so net worth is simply the sum of all accounts.

## 3. Internal accounts

These exist behind the scenes and appear only in reports.

| Internal account | Purpose |
|---|---|
| Opening balances | The other side of every opening balance |
| Currency exchange | Lets a cross-currency transaction balance in each currency |
| Valuation changes | Growth or loss from typed-in valuations |
| Realized gains | Profit or loss on sales |
| Share movements | Shares added or removed without cash |
| Reconciliation adjustments | The other side of an entry that balances a statement |

## 4. Posting rules, with examples

All examples are fictional. A script confirmed that each table adds up to zero in each currency.

**Opening balance of 5,000.00**

| Ledger account | Amount | Currency |
|---|---|---|
| Bank A | 5,000.00 | ILS |
| Opening balances | -5,000.00 | ILS |

Every account has exactly one opening balance, even if it is zero. Its date is the opening date of the account, and no entry of the account can be older. For a debt, the opening balance is negative.

**Expense split over two categories**

| Ledger account | Amount | Currency |
|---|---|---|
| Bank A | -350.00 | ILS |
| Groceries | 300.00 | ILS |
| Household | 50.00 | ILS |

**Salary: one deposit of 14,200.00 with its deductions**

| Ledger account | Amount | Currency |
|---|---|---|
| Bank A | 14,200.00 | ILS |
| Salary | -20,000.00 | ILS |
| Income tax | 3,000.00 | ILS |
| National insurance | 1,200.00 | ILS |
| Pension fund | 1,200.00 | ILS |
| Keren Hishtalmut | 400.00 | ILS |

**Transfer of 1,000.00.** Net worth, income and expenses do not change.

| Ledger account | Amount | Currency |
|---|---|---|
| Bank A | -1,000.00 | ILS |
| Bank B | 1,000.00 | ILS |

**Credit card purchase of 420.00**

| Ledger account | Amount | Currency |
|---|---|---|
| Credit card | -420.00 | ILS |
| Clothing | 420.00 | ILS |

**Credit card payment of 420.00.** This is a transfer, not a second expense.

| Ledger account | Amount | Currency |
|---|---|---|
| Bank A | -420.00 | ILS |
| Credit card | 420.00 | ILS |

**Refund of 80.00.** It goes to the original expense category and lowers it in the month the refund arrives.

| Ledger account | Amount | Currency |
|---|---|---|
| Credit card | 80.00 | ILS |
| Clothing | -80.00 | ILS |

**Currency exchange: 1,000.00 USD becomes 3,650.00 ILS, less a fee of 12.00 ILS**

| Ledger account | Amount | Currency |
|---|---|---|
| Dollar account | -1,000.00 | USD |
| Currency exchange | 1,000.00 | USD |
| Currency exchange | -3,650.00 | ILS |
| Shekel account | 3,638.00 | ILS |
| Bank fees | 12.00 | ILS |

A cancelled cheque is kept with an amount of zero, so its number stays in the register.

## 5. Order and running balances

Transactions are ordered by date, then by position within the day, then by order of entry. The order is the same in every register, and you can move a transaction up or down within its day to match a statement.

The opening balance is always the first entry of its day. A new entry goes to the end of its day, and so does one that gets another date.

The running balance follows this order even when the table is sorted or filtered differently. It includes rows that are hidden by a filter and excludes the recycle bin. It is calculated each time it is shown, so changing an old transaction corrects every later balance.

## 6. Currencies

**What the register columns mean**

| Row | Currency column | Exchange rate column |
|---|---|---|
| Ordinary entry in a shekel account | ILS | Empty |
| EUR 50.00 purchase, charged as 205.00 ILS on a shekel card | EUR | 4.1000, calculated from the two amounts |
| Entry in a dollar account | USD | The rate used to value it in the base currency |
| Transfer between accounts in different currencies | The account's own | The actual rate, calculated from the amounts sent and received |

**Amounts first, rates second.** For an exchange, you enter what left one account and what arrived in the other. Those two amounts are the truth, and the rate is calculated from them.

**Choosing a rate for a transaction**

1. The application proposes the newest stored rate on or before the transaction date, and shows the date of that rate.
2. A rate up to 7 days old is accepted, because rates are not published on weekends and holidays. An older one is highlighted and needs your confirmation.
3. You can type another rate for that transaction.
4. If there is no rate, you can still save. The transaction is marked "rate missing" until you supply one.

The rate is stored with the transaction and never changes automatically.

**Online rates** are fetched only when you ask. The source is the Bank of Israel, whose public service needs no account. It can be replaced by another one. A request contains only currencies and dates. A downloaded rate never replaces one you typed.

A rate between two foreign currencies is calculated through the shekel and labelled "calculated".

**The balance of an account** is the one of today. Entries with a later date are not in it, nor in any total. The register shows them, and what the balance will be after each of them, as projected.

**Totals of accounts** use the newest rate up to today. An account without any rate is left out, and the total says so. An old rate is marked.

**Base value.** Each posting also stores its value in the base currency (ILS by default), calculated with the transaction's own rate. Reports on income and expenses use these values.

**Changing the base currency** recalculates the base values from the original amounts and recorded rates. You see a preview and a list of missing rates first, and a backup is made. Original amounts and rates do not change.

**Currency effect.** For any account in a foreign currency:

> currency effect = balance at today's rate, minus the sum of the stored base values

**Proof of net worth.** Over any period, this must be exact to the last agora:

> closing net worth = opening net worth + opening balances of new accounts + income - expenses + realized gains + change in unrealized gains + valuation changes + shares added or removed + currency effect

Tested example, with a final rate of 3.70:

| Step | USD account | ILS account | In ILS |
|---|---|---|---|
| Opening 10,000.00 USD at 3.50 | 10,000.00 | | 35,000.00 |
| Exchange 1,000.00 USD, fee 12.00 ILS | -1,000.00 | 3,638.00 | expense 12.00 |
| Travel 100.00 USD at 3.60 | -100.00 | | expense 360.00 |
| Closing | 8,900.00 | 3,638.00 | 36,568.00 |

Proof: 35,000.00 - 372.00 + currency effect 1,940.00 = 36,568.00.

## 7. Rounding

| Value | Precision | Rule |
|---|---|---|
| Money | 2 decimal places | Halves round away from zero |
| Quantity | 8 decimal places | As entered. Split results are rounded at the eighth place. |
| Price | 8 decimal places | As entered |
| Exchange rate | 10 decimal places | As entered, or calculated from two actual amounts |
| Cost basis | 2 decimal places, total per lot | The last share sold from a lot takes whatever cost remains |

- Rounding happens once, at the end of a calculation.
- When an amount is divided, the parts always add up to the whole. Leftover agorot go to the parts with the largest remainders. Tested: 100.00 USD split as 33.33, 33.33 and 33.34 at a rate of 3.6512 becomes 121.70, 121.69 and 121.73, which is exactly 365.12.
- A difference is never hidden. If two amounts should match and do not, the application shows the difference and asks.

## 8. Assets valued by hand

This covers pension funds, provident funds, Keren Hishtalmut and other assets, and other liabilities.

- **Contributions and withdrawals** are transfers.
- **A valuation** says "this account was worth X at the end of this day". The application posts only the difference from the current ledger balance, so contributions are never counted twice.
- If you later add or change an earlier contribution, the adjustment is recalculated. The value you stated stays the same.
- **Valuation changes are not income.** They have their own line in the net worth report.
- **Employer contributions** can be recorded as income paid directly into the fund. If you leave them out, they appear as growth at the next valuation.

Tested example: the fund opens at 100,000.00, receives 2,000.00 in February, and is stated as 104,500.00 on 31 March. The adjustment is 2,500.00. A forgotten contribution of 1,000.00 dated 20 March is added later. The adjustment becomes 1,500.00, and the value is still 104,500.00.

Details, decided while building (decisions A75 and A76): an account has one value for a day. It counts at the end of the day, after every other entry, and it cannot be in the future. An opening balance other than zero is also a stated value. A debt that is valued by hand has a negative value.

For dates before the first valuation, reports say that no reliable value exists. If the newest valuation is more than 6 months old, the value is labelled an estimate. You can change that limit.

## 9. Editing, deleting and restoring

- Any transaction can be edited. The change is saved completely or not at all.
- Before a reconciled transaction is edited, a custom warning appears. If the amount, date or account changes, the affected reconciliation is marked "needs review". Changes to the comment, payee or category do not affect the statement, so they do not mark it.
- Deleting moves the whole transaction to the recycle bin, including both sides of a transfer. It immediately stops affecting balances, holdings, reports and budgets.
- Restoring runs the same checks as a new entry.
- Permanent deletion is possible only from the recycle bin, with a custom confirmation.

## 10. Reconciliation

Each side of a transfer is reconciled separately, because the two sides appear on different statements.

```mermaid
stateDiagram-v2
  direction LR
  state "In progress" as P
  state "Completed" as C
  state "Needs review" as R
  [*] --> P: enter dates and balances
  P --> C: difference is zero, or explained and confirmed
  C --> R: a reconciled entry changed
  R --> C: checked again
```

> cleared balance = statement opening balance + ticked entries
>
> difference = statement closing balance - cleared balance

- You can stop at any time. The ticked entries are kept, and you continue later.
- The opening balance is proposed from the previous reconciliation. If you enter a different one, the application lists what changed since then.
- Completion normally requires a difference of zero. Otherwise you choose: continue, complete with the difference and an explanation, or let an adjustment balance it. Nothing is ever balanced silently.
- **An adjustment** is an ordinary transaction of the account on the closing date of the statement. Its other side is the internal account "Reconciliation adjustments", so it is neither income nor expense. You see its date and amount first, give a reason, and confirm. It is linked to its statement, which then adds up without a difference.
- An account never gets a second adjustment for the same difference. If the statement is opened again, the existing adjustment is changed, or removed when everything is explained. One that a deleted statement has left belongs to the next statement.
- An adjustment can be edited and deleted like every reconciled entry, with the same question and the same "needs review". If it gets a category, it becomes an ordinary entry. Only a reconciliation can create one.
- Only the most recent reconciliation of an account can be reopened.
- A deleted entry that is restored is not reconciled any more.

**With a statement file (CSV or Excel)**

1. Choose the file and match its columns, or use a saved template.
2. Preview the result. Nothing is saved yet.
3. Rows already imported are marked as duplicates. Two identical purchases on the same day are recognized as two.
4. Suggested matches need the same amount to the agora and a close date. Reference and description strengthen a match.
5. You confirm matches. Uncertain ones are never accepted automatically.
6. Missing transactions can be created from the statement. Existing ones are never overwritten.

A close date is at most 10 days away. A suggestion is certain if nothing else fits, neither to the row nor to the entry, and the dates are at most 3 days apart. Details are in decisions A77 to A87.

## 11. Recurring transactions

- Each schedule has at most one occurrence per date, enforced by the database. This makes double posting impossible.
- Dates are calculated from the start date. A payment on the 31st falls on 28 February and returns to 31 March.
- At startup, everything that fell due while the computer was off is processed. Automatic items are posted with their due date, and a summary lists them. Other items wait for approval.
- A pending occurrence is not a transaction and affects no balance.
- Deleting a posted occurrence does not create it again.
- Dates that pass while a schedule is paused are skipped.
- A variable amount waits for approval, unless the user decided for this schedule that the estimate is posted.
- What cannot be posted automatically, for example because its category is inactive, waits together with the reason.
- A changed schedule applies to later dates only. What was posted or waits already stays as it is.

## 12. Budgets

- Actual spending is the sum of postings on expense categories, by transaction date, less refunds. Transfers, investment purchases and valuation changes are not on expense categories, so they never count.
- A budget on a category covers all its subcategories. If a subcategory has its own budget, that amount is part of the category's budget and is not added again. A warning appears if the parts exceed the whole.
- The overall limit is compared with total spending. It is never added to category budgets.
- Each line can be monthly, quarterly or annual.
- Carry-forward moves only an unused amount, only to the next period, and only within the same year. It moves when the period has ended, and includes what had moved into it. Overspending is not carried.
- Expenses without an exchange rate are not in the sums. Their number is shown.
- Alerts appear at 90 percent (adjustable) and above 100 percent.

## 13. Reports

Every report shows what is missing (rates, prices, valuations) instead of hiding it, and opens the transactions behind each number.

| Report | How it is calculated |
|---|---|
| Net worth | All account balances at the newest rate on or before the date, plus holdings at market value |
| Balances by account and currency | Original currency and base currency side by side |
| Income versus expenses | Category postings by transaction date. No transfers. Realized gains and valuation changes are shown separately. |
| Expenses by category, Income by category, Categories | Net of refunds, with subcategories, and the number of entries |
| Payees | The same postings, grouped by the payee of the entry. The totals equal those of income versus expenses |
| Cash flow | Change in cash accounts: money in, money out and both together, and grouped by the other side: income, expenses, card payments, investments, pension. Transfers between cash accounts cancel out. |
| Portfolio value and performance | See INVESTMENT_RULES.md |
| Realized and unrealized gains | See INVESTMENT_RULES.md |
| Asset allocation | By account type, security type and currency |
| Comparison between years | The reports above, side by side |
| Budget versus actual | Section 12 |

"Cash accounts" are the account types marked as cash: bank, cash and savings. Deposits can be included or not, with the choice of accounts.

**Periods.** Each entry belongs to the day of its transaction. A month, quarter or year that is not over ends today. The change of a balance is counted from the evening before the first day.

**Categories.** The total of a category contains its subcategories. What was entered directly on it is listed as "(no subcategory)". A transfer, a card payment, a purchase of securities and an opening balance are neither income nor expense. Fees and interest of an investment account have their own categories and are included.

**Choosing accounts** counts the income and expenses that were entered in these accounts. **Choosing a currency** shows only the accounts and entries in this currency, in their original amounts. Nothing is converted for it. Without this choice, everything is in the base currency, with the value that each entry got from its own rate.

**Money in and money out.** Each entry counts once, with what it changed in all chosen cash accounts together. If that is above zero, it is money in, otherwise money out. So of a salary, only what arrived is money in, and a transfer between two cash accounts is neither. Money in, plus money out, plus the change of exchange rates, is the change of the balances.

**Averages.** The reference lines of the chart are averages of the complete months (or quarters, or years) in the report. A month that is not over would make them too low. Amounts that the user typed count for a month, so for a quarter they are multiplied by three.

**The number of entries** counts each entry once, also if it has several lines in the same category.

**Why the net worth changed.** The report begins with the net worth of the evening before, and adds: opening balances of new accounts, income, expenses, realized gains, dividends, the growth of stated values, shares that were added or removed, the change of prices, and the change of exchange rates. The last two are calculated from the balances and holdings, not as a remainder:

- change of prices = change of (market value - cost) of all holdings
- change of exchange rates = change of (value at the newest rate - sum of the stored values)

Both ends come from the balances, and what is between them from the entries. If they do not meet exactly, the report says so.

**What is missing** is listed above the numbers:

| Missing | What the report does |
|---|---|
| The exchange rate of an account | The account is left out of the totals and named |
| The rate of an entry | It is left out of income and expenses, and counted in the message |
| The price of a security | Its cost is used, and it is named. Gains and returns that depend on it are "unknown" |
| The value of a pension fund that was never stated | Only what was paid in is used, and it is named |
| A new rate, price or stated value, when the last one is older than the usual limit | The old one is used, and named below the report with its date |

**Estimated** is every amount that contains one of the last three, except an old exchange rate: a security at its cost or with an old price, and an account with an old or no stated value. The mark stands before the amount itself and before every sum with it.

**Comparing** shows the time directly before, the same dates a year earlier, or any other dates. Before a whole month, quarter or year is the one before. A period that begins on the first of a month and is not over yet is compared with the same days of the one before: 1 to 25 December with 1 to 25 November. Any other period is compared with as many days directly before it. A difference in percent is only shown if the earlier amount is not zero, and for money out by its size.

**Files** contain the same numbers as the page, without rounding, because both are made from the same calculation. Dates and amounts are real dates and numbers in Excel.

## 14. Rules that must always hold

The integrity check verifies these before every backup, after every restore and update, and on request.

1. Every transaction adds up to zero in every currency.
2. The base values of every fully valued transaction add up to zero.
3. No saved transaction is unfinished.
4. The cost of all open lots equals the holdings balance of each investment account.
5. No holding is negative on any date.
6. A fully sold lot has no cost left.
7. An account valued by hand equals its stated value on each valuation date.
8. Each reconciled entry belongs to exactly one reconciliation.
9. The proof of net worth holds for the whole history.
10. Every account has exactly one opening balance, and no entry comes before it.
11. Every account agrees with its type: whether it is a debt, and whether it contains securities.
12. The first line of every ordinary transaction and opening balance belongs to an account: the one in which it was entered.
13. The adjustment that is linked to a completed statement is one of its entries.

Rule 9 needs the prices and rates of the day. So the net worth report proves it each time it is shown, for the period that it shows; "Everything" is the whole history. The integrity check covers all other rules. For rule 8, the check also adds up every completed statement.
