# Installation

For macOS, Windows and Linux. The [README](../README.md#supported-systems) lists which systems have really been tested. The application is still an early version, so keep the program that you use today until you have compared the results.

**On Windows,** the short guide [INSTALL_WINDOWS.md](INSTALL_WINDOWS.md) is all you need.

## The simplest way: a standalone package

It contains everything, needs no other program and no internet, and is made for one system. Get it from the [newest release](https://github.com/ehudy/personal-finance-manager/releases/latest) on GitHub:

| File | For |
|---|---|
| `personal-finance-manager-VERSION-macos-x86_64.dmg` | A Mac with an Intel processor |
| `personal-finance-manager-VERSION-macos-aarch64.dmg` | A Mac with an Apple processor (M1 or later) |
| `personal-finance-manager-VERSION-windows-x86_64.zip` | 64-bit Windows 10 or 11 |

**Mac.** Double-click the file. In the window that opens, drag "Personal Finance Manager" onto "Applications". Then open it from the folder Applications. It opens in your browser after a few seconds.

**Windows.** Right-click the file, choose "Properties", and tick "Unblock". Then choose "Extract All", with a folder that can stay where it is, but not in OneDrive. Double-click "Set up" in it. It creates a shortcut on the desktop and opens the application.

**To check the download first,** compare its checksum with the one in the file `SHA256SUMS.txt` of the same release:

| System | Command |
|---|---|
| Mac | `shasum -a 256 FILE` in Terminal |
| Windows | `Get-FileHash FILE` in PowerShell |
| Linux | `sha256sum FILE` |

For an update, the application does this for you: **Settings**, then **Check for updates**.

| | Mac | Windows |
|---|---|---|
| Start | Open it from Applications | Shortcut on the desktop |
| Stop | In the application: **Settings**, then **Stop the application** | The same |
| Try the demo | Drag "Personal Finance Manager Demo" to Applications too, and open it | Double-click "Demo" in the folder |
| Find a new version | **Settings**, then **Check for updates** | The same |
| Update | Drag the new version onto Applications and choose "Replace" | Unpack the new version beside the old one, double-click its "Set up", then delete the old folder |
| Remove | Stop it, then drag it to the Trash | Stop it, then delete the folder and the shortcut |

Your data is never inside the application. Updating and removing keep it: see the data folders in [section 6](#6-settings-of-this-computer).

**From an earlier version with a setup, such as 0.3.0,** to a package: open the package as described above. It stops the earlier version, finds your data, makes a safety copy and updates the database. Then delete the folder and the shortcut of the earlier version. It would refuse to open the newer database.

**The warning at the first start.** A file that was downloaded, and has no paid certificate from Apple or Microsoft, is stopped at first. Continue only if you trust where it came from.

- Mac: choose "Done". In System Settings, open "Privacy & Security", scroll down and click "Open Anyway".
- Windows: choose "More info", then "Run anyway". Other warnings are explained in the [guide for Windows](INSTALL_WINDOWS.md#if-windows-shows-a-warning).

**Without opening the application,** for example to restore a backup after a problem: on a Mac, right-click the application, choose "Show Package Contents", and go to `Contents/Resources/app/scripts/macos`. In Windows, open `scripts\windows` in the folder. The files there do the same as those in section 4.

The rest of this document is about the other two ways, a release archive and Git. If you use a package, only sections 6 and 7 concern you.

## 1. What you need

- macOS 13 or later, or 64-bit Windows 10 or 11, or a current 64-bit Linux.
- A current version of Chrome, Edge, Safari or Firefox.
- An internet connection for installing and updating. Daily use works offline.
- `uv`, a small tool that installs the right version of Python for the application. It needs no administrator rights and does not change a Python you already have.

Node.js, Docker and a database server are not needed.

### Install `uv`

macOS and Linux, in Terminal:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Windows, in PowerShell:

```powershell
winget install --id=astral-sh.uv -e
```

Close the window and open a new one, so that the system finds the new tool.

## 2. Get the application

Choose a folder that is not synchronized by iCloud, OneDrive, Dropbox or Google Drive, for example a folder directly in your user folder.

**From a release archive.** Unpack the archive in that folder. You get a folder named `personal-finance-manager-` followed by the version. Check it as described [above](#the-simplest-way-a-standalone-package). Use the file that ends with `.tar.gz`, and not "Source code", which lacks the finished interface.

**With Git.** This also needs [Node.js 24](https://nodejs.org), because the setup builds the interface. Replace `ADDRESS` with the address that the project shows under "Code".

```bash
git clone ADDRESS personal-finance-manager
```

## 3. Run the setup

**macOS and Linux.** In Terminal, go to the application folder and run:

```bash
sh scripts/run.sh setup
```

**Windows.** Open the application folder and double-click `scripts\windows\setup.cmd`.

The setup:

1. Installs the correct Python and the exact packages, for this application only.
2. Creates the data folder and an empty database.
3. Creates a shortcut named "Personal Finance Manager": on the desktop in Windows and macOS, in the application menu in Linux.
4. Starts the application and opens it in your browser.

You can run the setup again at any time. It repairs the installation and never replaces an existing database. Run it again also after moving the application folder.

In a terminal, you can add these options to the setup:

| Option | Effect |
|---|---|
| `--no-shortcut` | Creates no shortcut. |
| `--shortcut-folder FOLDER` | Creates the shortcut in this folder. Give its complete path. |
| `--no-start` | Installs, but does not start the application. |
| `--no-browser` | Shows the address instead of opening it. This also works when starting and updating. |

## 4. Daily use

| Action | Windows | macOS | Any system, in a terminal |
|---|---|---|---|
| Start | Desktop shortcut | Desktop shortcut | `sh scripts/run.sh start` |
| Stop | `scripts\windows\stop.cmd` | `scripts/macos/stop.command` | `sh scripts/run.sh stop` |
| Check | `scripts\windows\status.cmd` | `scripts/macos/status.command` | `sh scripts/run.sh status` |
| Back up | `scripts\windows\backup.cmd` | `scripts/macos/backup.command` | `sh scripts/run.sh backup` |
| Restore | `scripts\windows\restore.cmd` | `scripts/macos/restore.command` | `sh scripts/run.sh restore` |
| Demo | `scripts\windows\demo.cmd` | `scripts/macos/demo.command` | `sh scripts/run.sh demo` |

In a Windows terminal, write `scripts\run.cmd` instead of `sh scripts/run.sh`.

You can also stop it in the application: **Settings**, then **Stop the application**. Closing the browser does not stop the application at once. It keeps running in the background until nobody has used it for 20 minutes, which you can change in **Settings**, or until you stop it or shut down the computer. That is safe at any time.

On a Mac, the shortcut opens a small Terminal window that you can close. If macOS refuses to open a file from a downloaded archive, use the command in the last column.

**The demo** shows the application with an invented household. It has its own data folder, backup folder and port, so it never touches your data, and both can run at the same time. The first start takes about half a minute. `sh scripts/run.sh demo --reset` brings back the original demo data, and `demo --stop` stops it.

## 5. Updating

| Installed with | How to update |
|---|---|
| Git | `sh scripts/run.sh update`, or `update` in the `scripts/macos` or `scripts\windows` folder |
| Archive | Unpack the new version next to the old one and run its setup. It stops the old version, finds your data and moves the shortcut. Then delete the old folder. |

An update never starts by itself. It shows the new version and asks first. Your database is copied and checked before anything changes, and if something fails you get the previous version back.

## 6. Settings of this computer

The file `config.toml` in the data folder holds settings that belong to one computer. The setup creates it with explanations. The same text is in [config.example.toml](../config.example.toml).

| Setting | Meaning |
|---|---|
| `port` | The local address the application uses. Change it if another program uses 8080. |
| `repository` | The project on GitHub that "Check for updates" asks, as `owner/name`. Only needed if your copy comes from somewhere else. |
| `data_folder` | A different place for the database, for example a second internal disk. It must not be a synchronized or network folder. On Windows, other accounts of the computer may be able to open an existing folder on another drive, so check who has access to it. |

Restart the application after changing the file.

**To move existing data to another folder:** stop the application. Move every file whose name begins with `pfm.sqlite3`, and the `safety` folder, to the new folder. After a crash there can be up to three such files, and they belong together. `config.toml` stays where it is. Then enter the new folder as `data_folder` and start the application. If something was forgotten, the application says so. It never quietly begins with an empty database.

| System | Data folder |
|---|---|
| Windows | `%LOCALAPPDATA%\PersonalFinanceManager` |
| macOS | `~/Library/Application Support/PersonalFinanceManager` |
| Linux | `~/.local/share/personal-finance-manager` |

## 7. Problems

| What you see | What to do |
|---|---|
| "The setup needs uv" | Install it (section 1), then open a new window. |
| "Required uv version" | Your `uv` is too old. Run `uv self update`, or `winget upgrade astral-sh.uv` in Windows. |
| "The application was changed or moved to another folder" | Run the setup again. |
| "The application must be moved to its place first" | On a Mac: drag it into the folder Applications, and open it there. |
| "The application could not start" | Run the setup again. It repairs damaged files of the application. |
| Windows or macOS warns about a file from the internet | This is normal for programs without a paid signature. Continue only if the archive comes from the project itself and its checksum is right. |
| "Port 8080 is used by another program" | Close that program, or change `port` in `config.toml`. |
| "This page is not connected" | The application opens only with its shortcut. A copied address, or a link opened in another tab, does not work. For a second window, use the shortcut again. |
| "This page is no longer connected" | The application was started again after you opened this page. Use the shortcut, and continue in that window. |
| "The application is not running" | Use the shortcut. If your data is on another drive, make sure that it is connected. Everything that was saved is still there. |
| "This folder is synchronized" | Choose a data folder outside iCloud, OneDrive, Dropbox and Google Drive. |
| "The disk is full" | Free some space on the disk with the data folder. Nothing was changed. |
| "The database is not in its place" | Connect the drive that holds it. If you moved it, see section 6. |
| "This file belongs to another database" | The newest entries of a database can be in a second file, whose name ends with `-wal`. It must stay next to its own database. Follow the message, and do not delete the file. |
| "The database was created by a newer version", or "your data already belongs to the newer version" | You opened an older version. Use the newer one. Nothing was changed. |
| "GitHub could not be reached" | Check the internet connection. Everything else works without it. |
| "The database is damaged" | Nothing was changed. Follow [BACKUP_RESTORE.md, section 7](BACKUP_RESTORE.md#7-after-a-failed-update-or-with-a-damaged-database). |
| The update cannot reach the repository | Check the internet connection. The installed version keeps working. |

More detail is in the `logs` folder of the data folder. The logs contain no payees, amounts or account names.

## 8. Removing the application

1. Stop the application.
2. Delete the application folder and the shortcut.

Your data stays in the data folder until you delete it yourself. Make a backup first if you may need it again.
