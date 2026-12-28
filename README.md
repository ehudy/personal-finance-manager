# Personal Finance Manager

A personal finance application that runs on your own computer. It opens in your web browser, works without the internet, and keeps all your data in your hands.

It combines the fast, keyboard-first entry of classic desktop programs such as Quicken 2004 with a double-entry accounting engine that keeps every balance exact.

![The dashboard with invented data](docs/images/dashboard.png)

> **Early version.** It was developed and used on a Mac with an Intel processor. On the other systems only the automated tests have run, and nobody has installed it there by hand yet. The import from Quicken was tested with invented files and one small export of a real Quicken 2004. Keep the program that you use today until you have compared the results.

## What it does

- **Registers** for bank accounts, credit cards, cash and loans, with running balances, split entries, transfers, search, and suggestions while you type
- **Several currencies**, with exchange rates from the Bank of Israel or typed by you
- **Investments:** purchases, sales, dividends, splits, four cost methods, prices and performance
- **Pension funds and other assets**, with values from your statements
- **Reconciliation** with bank and card statements, and import of statements from CSV and Excel files
- **Recurring transactions and budgets**
- **Dashboard and reports** with comparisons, the entries behind each number, and export to Excel and CSV
- **Import from Quicken** through QIF files, with a preview and a report that compares every balance
- **Backup and restore**, also as readable text that needs no special program
- **Help** inside the application, and a **demo** with an invented household

<details>
<summary>More pictures, all with invented data</summary>

**A register**

![The register of a bank account](docs/images/register.png)

**Investments**

![The page about investments](docs/images/investments.png)

**A report**

![A report about income and expenses](docs/images/report.png)

</details>

## Private by design

- **Local only.** The application accepts connections only from your own computer. There is no account, no cloud, no subscription and no tracking.
- **Your data is yours.** It is one database file in a folder of your user account, separate from the program. Updating or removing the program keeps it.
- **The internet is optional.** Two buttons use it, and only when you press them: one gets exchange rates, and one looks for a new version. Neither sends anything about you.
- The database and the backups are not encrypted. Turn on the disk encryption of your computer. [What is protected and what is not](docs/SECURITY.md)

## Supported systems

| System | Package | Automated tests | Installed and used by hand |
|---|---|---|---|
| macOS 13 or later, Intel | `macos-x86_64.dmg` | Pass | **Yes** |
| macOS 13 or later, Apple processor (M1 or later) | `macos-aarch64.dmg` | Pass | Not yet |
| Windows 10 or 11, 64-bit | `windows-x86_64.zip` | Pass | Not yet |
| Linux, 64-bit | `.tar.gz` with a setup | Pass | Not yet |

The automated tests ran on an Intel Mac of the developer, and on computers of GitHub with macOS 26 (Apple processor), Windows Server 2025 and Ubuntu 26.04. They also install the application, start, update and remove it. The last run on the computers of GitHub was with version 0.16.1. But they are no real user's computer: they see no warnings, no virus scanner and no desktop. If you are the first on your system, [please report](https://github.com/ehudy/personal-finance-manager/issues) what is different from the guide.

Any current browser works. The tests use Chrome.

## Download and install

Get the file for your system from the [newest release](https://github.com/ehudy/personal-finance-manager/releases/latest). The packages contain everything, and need no other program.

**Windows:** right-click the ZIP file, choose **Properties** and tick **Unblock**. Then choose **Extract All**, open the new folder and double-click **Set up**. The [guide for Windows](docs/INSTALL_WINDOWS.md) has every step, and explains the warnings.

**Mac:** open the file, drag **Personal Finance Manager** onto **Applications**, and open it from there.

Both systems warn at the first start, because the application has no paid certificate. The [installation guide](docs/INSTALLATION.md) explains what to do, how to check the download, and how to install on Linux or from the source.

## First steps

1. **Look around in the demo.** It has 19 accounts and two years of invented entries, and never touches your own data. On Windows, double-click **Demo**; on a Mac, open **Personal Finance Manager Demo**.
2. **Add your accounts** with their balance on a day of your choice, and begin to type. The question mark beside the title of each page opens the help for it.
3. **Coming from Quicken?** Export everything to a QIF file, and choose it on the page **Import / Export**. You see what was found before anything is saved. [Moving from Quicken](docs/MIGRATION_GUIDE.md)
4. **Back up.** The page **Backup / Restore** makes a checked copy, and reminds you after every 10 entries. Keep copies on another drive. [Backup and restore](docs/BACKUP_RESTORE.md)

## Updating

Open **Settings** and press **Check for updates**. If there is a new version, the page links to the right file and compares your download with the published checksum. Then install it in the same way as the first time. Your data is kept, and a safety copy is made before the database is changed. The application never installs anything by itself.

## Documents

| For users | For developers |
|---|---|
| [Installation](docs/INSTALLATION.md), [on Windows](docs/INSTALL_WINDOWS.md) | [Contributing](CONTRIBUTING.md) |
| [User guide](docs/USER_GUIDE.md) | [Development](docs/DEVELOPMENT.md): set up, run, test |
| [Backup and restore](docs/BACKUP_RESTORE.md), [recovery test](docs/RECOVERY_TEST.md) | [Architecture](docs/ARCHITECTURE.md) and [decisions](docs/DECISIONS.md) |
| [Moving from Quicken](docs/MIGRATION_GUIDE.md) | [Database](docs/DATABASE_SCHEMA.md) |
| [Security](docs/SECURITY.md) | [Accounting rules](docs/ACCOUNTING_RULES.md) and [investment rules](docs/INVESTMENT_RULES.md) |
| [What changed](CHANGELOG.md) | [Versions and releases](docs/RELEASING.md) |

## License

[MIT](LICENSE): you may use, change and share this application freely, as long as the notice stays with it. It comes without any warranty. The parts made by others are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) with their licenses.

This project is not connected with Quicken Inc. or Intuit. Quicken is a trademark of its owner, and is named here only to describe the import.
