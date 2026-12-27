# Investment rules

These calculations are for personal tracking, not for tax returns.

## 1. The model

- **Holdings are kept at cost** in the ledger. Market value is calculated from quantity and price and is never posted.
- **A lot** is one purchase: an original date, a quantity and a total cost.
- **Movements** record every change to a lot. The remaining quantity and cost are the sums of its movements, so holdings can be calculated for any past date.
- An account's cash has one currency. Each holding is kept in the currency of its security.

## 2. Cash: internal or linked

| Choice | What happens on a purchase |
|---|---|
| Internal | Cash inside the investment account goes down |
| Linked | The linked bank account goes down. The investment account shows only securities, so the cash is not counted twice. |

You can switch later, but only when the internal cash balance is zero. Past entries stay as they are.

## 3. Posting rules, with examples

**Purchase: 100 shares at 10.00, commission 5.00.** The commission is part of the cost and is not also an expense.

| Ledger account | Amount | Currency |
|---|---|---|
| Holdings | 1,005.00 | USD |
| Cash | -1,005.00 | USD |

**Purchase of a dollar security from a shekel account: 10 shares at 200.00, commission 5.00, bank charges 7,338.30 ILS**

| Ledger account | Amount | Currency |
|---|---|---|
| Holdings | 2,005.00 | USD |
| Currency exchange | -2,005.00 | USD |
| Currency exchange | 7,338.30 | ILS |
| Cash | -7,338.30 | ILS |

**Purchase with a commission from another account.** 10 shares at 100.00 USD, paid from the cash of the account. The bank charges 36.50 ILS for it. The rate of the day is 3.70, so the commission is worth 9.86 USD.

| Ledger account | Amount | Currency | Value in ILS |
|---|---|---|---|
| Cash | -1,000.00 | USD | -3,700.00 |
| Holdings | 1,009.86 | USD | 3,736.50 |
| Bank | -36.50 | ILS | -36.50 |
| Currency exchange | -9.86 | USD | -36.50 |
| Currency exchange | 36.50 | ILS | 36.50 |

- It is one entry, so everything is saved, changed and deleted together. The commission is counted once: in the cost of the shares.
- The transaction keeps both amounts: what the account paid, and what that is worth in the currency of the security. You type one of them, and the other follows from the exchange rate, which is recorded with the transaction. If you type both, they count as they are.
- The commission never says what the shares cost in another currency. That is the rate of the day. In the base currency, the cost contains what was really paid for the commission.
- A sale works the same way: the commission lowers the gain, and not the money that comes in.
- If the same account pays for the shares and for the commission, there is one line for both.

**Sale: 40 shares at 12.00, fee 3.00, tax withheld 18.75.** The shares cost 402.00. Proceeds after the fee are 477.00, so the gain is 75.00.

| Ledger account | Amount | Currency |
|---|---|---|
| Cash | 458.25 | USD |
| Tax withheld | 18.75 | USD |
| Holdings | -402.00 | USD |
| Realized gains | -75.00 | USD |

**Dividend of 50.00 with 12.50 tax withheld**

| Ledger account | Amount | Currency |
|---|---|---|
| Cash | 37.50 | USD |
| Tax withheld | 12.50 | USD |
| Dividends | -50.00 | USD |

**Reinvested dividend: 37.50 buys 2.5 shares at 15.00.** This creates a new lot dated on the reinvestment day.

| Ledger account | Amount | Currency |
|---|---|---|
| Holdings | 37.50 | USD |
| Dividends | -37.50 | USD |

**Shares added without cash, with a cost of 800.00.** You enter the quantity, the original date and the cost.

| Ledger account | Amount | Currency |
|---|---|---|
| Holdings | 800.00 | USD |
| Share movements | -800.00 | USD |

**Shares moved between two investment accounts, with a cost of 1,245.00.** No profit or loss arises.

| Ledger account | Amount | Currency |
|---|---|---|
| Holdings, account Y | 1,245.00 | USD |
| Holdings, account X | -1,245.00 | USD |

Removing shares without cash is the reverse of adding them and creates no gain. A stock split has no postings, because the cost does not change. Interest and account fees are ordinary income and expenses, linked to the investment account.

### Calculating one value from the other three

Shares, price, commission and total belong together. The total is shares × price plus the commission, and for a sale, minus the commission. Tax comes afterwards.

| Calculated | How |
|---|---|
| Total | Shares × price, with the commission |
| Price | (Total - commission) / shares, rounded to 8 decimals |
| Shares | (Total - commission) / price, rounded to 8 decimals |
| Commission | Total - shares × price |

- The total stays exactly as it was typed. If the rounded price or number of shares leads to another amount, the difference is shown.
- A price in agorot is divided by 100, as in section 9.
- A commission in another currency counts with its value in the currency of the security.
- A negative result, a price of zero and a total that is too small are refused.
- **Whole shares.** If a security can only be bought in whole shares, the calculated number is rounded down, the total becomes smaller, and the rest is shown. A purchase of a fraction is refused. Fractions from splits and reinvested dividends can still be sold.

## 4. Preventing negative holdings

A sale, removal or transfer of more shares than the account held on that date is refused. Short selling is not supported.

## 5. Cost basis methods

FIFO is the default. You can set another default, and choose a method for each sale. The method and the exact lots are saved with the sale.

Tested example. Lot 1: 100 shares costing 1,005.00. Lot 2: 50 shares costing 600.00. Sale: 120 shares at 15.00 with a fee of 6.00, so proceeds are 1,794.00.

| Method | Shares taken | Cost | Gain | Remaining 30 shares cost |
|---|---|---|---|---|
| FIFO | 100 from lot 1, 20 from lot 2 | 1,245.00 | 549.00 | 360.00 |
| LIFO | 50 from lot 2, 70 from lot 1 | 1,303.50 | 490.50 | 301.50 |
| Average cost | 120 at an average of 10.70 | 1,284.00 | 510.00 | 321.00 |
| Specific lots | 90 from lot 1, 30 from lot 2 | 1,264.50 | 529.50 | 340.50 |

**How average cost works with lots.** The application first spreads the total remaining cost evenly over all open shares of that security in that account. The total does not change. It then takes shares from the oldest lots. The averaging is permanent for those shares: a later FIFO sale uses the averaged costs. The form says this before you confirm.

## 6. Rounding of cost

When part of a lot is sold, its cost is rounded to the cent, and the rest stays in the lot. The final sale takes whatever remains, so no cent is lost or created. Tested: 3 shares costing 100.00, sold one at a time, cost 33.33, 33.34 and 33.33.

## 7. Splits and reverse splits

- You enter the security, the date and the ratio once. It applies to every account that held the security on that date.
- Quantities change and total cost does not. Tested: after a 2-for-1 split, 100 shares costing 1,005.00 become 200 shares costing 1,005.00.
- A reverse split can leave a fraction. A 1-for-3 split turns 100 shares into 33.33333333. If the broker pays cash for the fraction, record it as a sale of that fraction.
- The form shows the new quantity so that you can compare it with the broker's statement.

## 8. Moving shares between accounts

Each lot keeps its original purchase date and cost. A partial lot is divided. Tested: moving 120 of the 150 shares in section 5 creates two lots in the new account, with the original dates and costs of 1,005.00 and 240.00.

## 9. Prices and market value

- Prices are typed in. There is no automatic download. One screen lists every security you hold, so all prices can be updated together.
- The price of each purchase and sale is saved as price history, but never replaces a price you typed.
- **Agorot.** A security can be marked as quoted in hundredths. Tested: 1,000 shares at 3,512 agorot are worth 35,120.00 ILS. The same setting suits bonds quoted per 100 of face value.
- Market value uses the newest price on or before the date and shows how old it is. A price older than 30 days is marked. You can change that limit. After a split, an older price is converted by its ratio.

## 10. Editing past investment transactions

Before saving, the application recalculates everything that follows. There are three outcomes:

| Outcome | What happens |
|---|---|
| Nothing later is affected | Saved |
| Later results change | A preview lists each affected sale with its old and new gain. You confirm or cancel. |
| The change is impossible, for example shares sold later would no longer exist | Refused, with a list of the transactions that depend on it |

A sale keeps its lots. If you add an older purchase later, past sales are not reassigned. You can ask for reassignment as a separate action, with a preview.

A split is a fact about the security, so it is applied automatically to a purchase that you add later with an earlier date. The preview shows it.

## 11. Gains and performance

These are always shown separately:

| Item | Calculation |
|---|---|
| Realized gain | Proceeds after fees, less the cost of the shares sold |
| Unrealized gain | Market value, less remaining cost |
| Dividends and interest | Before tax withheld |
| Fees | Trading commissions are already inside the gains. The report lists them for information and does not subtract them again. |
| Deposits and withdrawals | Not a gain |

**Foreign securities** separate price from currency. Tested: 1,000 USD invested at a rate of 3.50 is now worth 1,200 USD at a rate of 3.30. The price effect is 660 ILS, the currency effect is -200 ILS, and the total is 460 ILS.

**Annual return** is money-weighted: the steady yearly rate that explains your deposits, withdrawals and final value. Tested: 1,000 that grows to 1,100 in one year returns 10.00 percent. It is calculated in Decimal, like everything else. It is shown only for a period of at least 365 days, because a short one would be exaggerated. The return of the period itself is always shown.

Deposits are money and shares that come into the account from outside. If the cash is in a linked account, each purchase is a deposit, and each sale or dividend is a withdrawal. A commission that another account pays is a deposit as well.

**Missing data is never guessed.** If a price or an exchange rate is missing, the result is "unknown", and the page says what is missing. An old price is used, but marked.

## 12. Not included

Short selling, options and margin are not supported. Mergers, spin-offs and returns of capital have no form of their own. Mergers and spin-offs can be recorded by removing and adding shares. The import from Quicken lists returns of capital instead of guessing. If the real files contain them (Q6), they need a decision.
