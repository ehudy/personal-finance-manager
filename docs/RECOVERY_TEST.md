# Recovery test

This proves that you can lose a computer without losing your finances. It uses the [demo](USER_GUIDE.md#21-the-demo), so no real data is needed, and nothing can happen to yours.

**Time:** about one hour. **You need:** a Mac, a Windows computer and a USB drive. Part A needs only one computer. The test was not done with Windows yet, so your result is welcome.

If something is not as described here, stop and write down what you see. A test that finds a mistake is a good test. If the instructions are unclear, that is a mistake too.

## Part A: One Mac

1. Start the demo: see [INSTALLATION.md, section 4](INSTALLATION.md#4-daily-use).
2. In the account "Harbor Bank", enter an expense of today: payee `Recovery test 1`, category `Food`, withdrawal `123.45`.
3. Choose **Reports**, then **Balances of accounts**, and press **Excel**. Keep the file. It is called the *first list* from here on.
4. Choose **Backup / Restore**. Press "Change ..." and choose the USB drive.
5. Press **Back up now**, and after that **Portable backup**. Both must appear in the list. Their names begin with `PFM-DEMO-`.
6. Enter another expense: payee `Recovery test 2`, withdrawal `99.99`. It is in no backup.
7. Press **Reset the demo ...** in the violet line. Both entries are gone. This is the lost computer.
8. Choose **Backup / Restore**, open the menu with three dots beside the file that ends with `full.zip`, and choose "Restore ...". Look at the preview, then press "Replace my data".
9. Check the [points below](#what-must-be-the-same).
10. Repeat steps 7 to 9 with the file that ends with `portable.zip`. The result must be the same.

## Part B: From the Mac to Windows

1. Take the USB drive with both files from part A to the Windows computer.
2. Install the application there by following only [INSTALLATION.md](INSTALLATION.md). Do not ask anybody for help: the instructions are part of the test.
3. Start the demo. It shows its own original data, without your entry `Recovery test 1`.
4. Choose **Backup / Restore**, press "Choose another file ..." and select the file on the USB drive that ends with `full.zip`. Restore it.
5. Check the [points below](#what-must-be-the-same).
6. Do the same with the file that ends with `portable.zip`.

## Part C: From Windows to the Mac

1. On the Windows computer, enter an expense: payee `חזרה למק`, withdrawal `45.60`.
2. Make a new *first list*, and both kinds of backup on the USB drive, as in part A, steps 3 to 5.
3. On the Mac, press "Reset the demo ...", then restore both files, one after the other, as in part B.
4. Check the points below each time.

## What must be the same

| Look at | It must show |
|---|---|
| Accounts | Every balance as in the *first list*, in its own currency and in shekels |
| Harbor Bank | `Recovery test 1` with 123.45 is there. `Recovery test 2` is not |
| Investments | The same number of shares of each security |
| Payees | Names in Hebrew are readable, and written from right to left |
| Recurring transactions, Budgets, Reconciliation | The same plans, amounts and the unfinished statement of "Family Card" |
| Settings, **Check my data now** | No problems |

Restore on the same day, or compare carefully: recurring transactions that fall due in the meantime are entered after the restore. This is right, and changes the balances.

## If the application does not open any more

Try this once, on one of the two computers. It is the emergency for which the files for double-clicking exist.

1. Stop the demo: `sh scripts/run.sh demo --stop`, or `scripts\run.cmd demo --stop` in Windows.
2. Rename the data folder of the demo, `PersonalFinanceManager-demo`. Where it is: [INSTALLATION.md, section 6](INSTALLATION.md#6-settings-of-this-computer). The computer now looks as if it had never been used.
3. Start the demo and restore the backup from the USB drive, as before.
4. Delete the renamed folder.

## Results

| Part | Date | Version, from and to | Complete backup | Portable backup | Remarks |
|---|---|---|---|---|---|
| A: one Mac | | | | | |
| B: Mac to Windows | | | | | |
| C: Windows to Mac | | | | | |

What the automatic tests already prove on the Mac: both kinds of backup give the same records and the same reports, also for the complete demo household. A backup of every version of the database since backups exist can be restored. Damaged, incomplete and newer files are refused.

**Afterwards:** with real data, repeat part B or C once a year, and always before you give an old computer away.
