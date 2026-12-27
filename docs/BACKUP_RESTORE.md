# Backup and restore

The automated tests make and restore backups on macOS, Windows and Linux. Moving a backup from one of these systems to another is expected to work, but was not tried yet. Everything here is on the page **Backup / Restore** of the application.

> A backup contains your complete finances and is not encrypted. Keep it as safe as your bank papers.

The source code repository is not a backup of your finances. It holds only the program. If you lose the computer without a backup file, your financial data is gone.

## 1. Two kinds of backup

| | Complete | Portable |
|---|---|---|
| File | `PFM-2026-12-22-1530-full.zip` | `PFM-2026-12-22-1530-portable.zip` |
| Contains | The SQLite database | All data as readable JSON text |
| Best for | Fast, exact recovery | Long-term access, even without this application |

Both work on every supported operating system: a backup made on Windows can be restored on a Mac, and the reverse. They contain no folder names, and all text is stored in the same encoding.

Both contain all financial data and application settings. Both include a description file with the backup format version, application version, database version, date, checksums, row counts and totals. If there is already a file with the same name, the new one gets a number, and nothing is overwritten.

Settings that belong to one computer, such as the port and folder locations, are not part of a backup.

## 2. Creating a backup

1. Saving pauses for a moment.
2. The database is copied with SQLite's own backup function, never as a plain file copy.
3. The copy is opened and checked: structure, links, and every accounting rule.
4. Row counts and totals are compared with the live database.
5. The file is written to your folder under a temporary name, read back, turned into a database again, and compared with the copy record by record.
6. It receives its final name, and only now is the backup recorded as successful.

If any step fails, you are told why, the unfinished file is removed, and the reminder counter does not change.

Step 4 is essential. In testing, a plain copy of an open database lost 50 of 150 transactions, and SQLite still reported the copy as healthy.

## 3. The reminder

- It appears after 10 new transactions since the last successful backup. A transaction counts once, however many ledger entries it has.
- "Remind me later" hides it until the next start or 10 more transactions, whichever comes first. The number of transactions that are in no backup stays visible in the sidebar.
- The page shows the date of the last backup. The dashboard shows it too.
- Opening balances count as well. Changing or deleting a transaction does not count.
- After restoring, it counts from the backup that was restored.

## 4. Where to keep backups

- "Download backup" makes the same complete backup and hands it to the browser, which stores it like every download. It counts for the reminder when the page has received all of it. It can be restored with "Choose another file ...". Move it out of the downloads folder to a safe place.

- The default folder is `PersonalFinanceManager Backups` in your user folder. It is separate from the application, but on the same disk as the database, so it does not protect you if the disk fails.
- Copy backups regularly to a USB drive, or choose the USB drive as the backup folder. If the drive is not connected, you are told so, and the backup is not quietly made somewhere else.
- Old backups are never deleted by the application.
- The application warns you about a folder that is synchronized to the cloud.

The application also makes safety copies before every migration, update and restore, checks each one, and keeps the 10 most recent in the `safety` folder of the data folder. The highest number is the newest. They are on the same disk and do not replace your own backups.

## 5. Restoring

1. Choose a backup from the list, or "Choose another file ..." for one on another drive.
2. The application checks the whole file: checksums, structure, accounting rules, version.
3. A preview shows the date, version, number of accounts and transactions, and net worth, next to your current data.
4. You confirm in a custom dialog.
5. The current database is saved as a safety copy.
6. The restored database is prepared and checked in a separate file, then takes the place of the current one in a single step.
7. If anything fails, the current database stays or returns.
8. The page opens again with the restored data. Other open windows of the application are disconnected, because they show data that no longer exists.

| Backup version | Result |
|---|---|
| Same as the application | Restored |
| Older | Updated while being prepared, then restored |
| Newer | Refused, with advice to update the application first |

A backup made from development, demo or test data cannot be restored into production, and the reverse. Backups of the demo are named `PFM-DEMO-...` and have their own folder, `PersonalFinanceManager-demo Backups`.

### If the application does not open

If the database is damaged, use the files for double-clicking in the folder of the application, or a terminal:

| | macOS | Windows | Terminal |
|---|---|---|---|
| Back up | `scripts/macos/backup.command` | `scripts\windows\backup.cmd` | `sh scripts/run.sh backup` |
| Restore | `scripts/macos/restore.command` | `scripts\windows\restore.cmd` | `sh scripts/run.sh restore` |

Restoring lists the newest backups, shows the preview and asks. It stops the application first and starts it again. A backup in another folder is given as a complete path behind `restore`. A damaged database is not deleted: it is kept in the `safety` folder.

## 6. Moving to another computer

Use this for a new computer, or after losing the old one. The two may use different operating systems.

1. On the old computer, make a complete backup to a USB drive.
2. On the new computer, install the same or a newer version: see [INSTALLATION.md](INSTALLATION.md).
3. Open **Backup / Restore**, press "Choose another file ..." and select the file on the USB drive.
4. Compare the net worth and account balances with the old computer.
5. Stop using the old one. Two live copies cannot be merged later.

If the old computer is lost, begin at step 2 with your latest backup. If the application itself can no longer be installed, the portable backup can be opened with any text editor.

To try all of this with invented data before you need it, follow the [recovery test](RECOVERY_TEST.md).

## 7. After a failed update, or with a damaged database

**An update failed.** The previous version is already back. The message says what went wrong, and the log has the details.

**The computer lost power, or the window was closed, during an update.** Run the setup again from the application folder. The database is either the old one or the complete new one, never a mixture. If a later update then says that files were changed on this computer, run `git reset --hard` in the application folder first. That repairs the application files and does not touch your data.

**You want to return to an older version.** An older version cannot open a database that a newer one has changed. To go back:

1. Stop the application.
2. In the data folder, create a folder named `newer`. Move every file whose name begins with `pfm.sqlite3` into it. There may be up to three, and they belong together. Do not delete them.
3. In the `safety` folder, find the copy made before the update. The names begin with a number, and the highest is the newest. After it come the date and the word `migration` or `update`. Copy it to the data folder and name the copy `pfm.sqlite3`.
4. Get the older version. Unpack its package or archive or, if you installed with Git, run `git log --oneline` in the application folder, and then `git reset --hard` with the letters in front of that version.
5. Run the setup of the older version.

Everything entered after the update is missing from that copy.

**The database is damaged.** The application refuses to open it and changes nothing. Restore your latest backup as described in [section 5](#if-the-application-does-not-open). It keeps the damaged file. If a safety copy is newer than your backup, follow steps 1 to 3 with it instead, then start the application.
