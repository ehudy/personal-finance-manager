# Installing on Windows

For 64-bit Windows 10 or 11. You need nothing else: no other program, no account and no administrator password. The internet is only needed for the download.

> **Not yet installed by hand on a real Windows computer.** The automated tests install, start, update and remove this package on a Windows Server of GitHub. They cannot show what a person sees, such as warnings, the shortcut on the desktop or a virus scanner. So please write down whatever looks different from this page, and [report it](https://github.com/ehudy/personal-finance-manager/issues).

## Installing

1. **Download** the file `personal-finance-manager-VERSION-windows-x86_64.zip` from the [newest release](https://github.com/ehudy/personal-finance-manager/releases/latest). It is usually put into the folder Downloads.
2. **Unblock it.** Right-click the file, choose **Properties**, tick **Unblock** at the bottom, and press **OK**. If there is no such box, go on. This avoids most of the warnings below. Do it only if you know where the file came from.
3. **Unpack it.** Right-click the file, choose **Extract All**, and choose a place where the folder can stay, for example `C:\Users\YOUR NAME`. Not OneDrive, and not a USB stick.
4. Open the new folder and double-click **Set up**. A black window shows what is happening. After about a minute it says "The setup is complete." and the application opens in your browser. Press any key to close the black window.

From now on, use the shortcut **Personal Finance Manager** on your desktop. Keep the unpacked folder, because the application is in it.

To look around first, double-click **Demo** in the folder. It shows an invented household and never touches your own data.

## If Windows shows a warning

The application has no paid certificate, so Windows does not know it. Continue only if the file came from the project itself, or from somebody you trust.

| What you see | What to do |
|---|---|
| "Windows protected your PC" | Press **More info**, then **Run anyway**. |
| "The publisher could not be verified" or "Open File - Security Warning" | Press **Run**. |
| The same warning once more when you use the shortcut for the first time | The same. Afterwards it does not come back. |
| "Smart App Control blocked an app" | Windows 11 offers no exception for a single application. First delete the unpacked folder, unblock the ZIP file as in step 2, and unpack it again. If it is still blocked, the application cannot be used while Smart App Control is on. Whether to turn it off is your decision: it protects the whole computer. |
| Your virus scanner stops it or moves files away | Do not turn the scanner off. Ask the person who gave you the application. |
| Windows Firewall asks about networks | Press **Cancel**. The application works only inside your computer and needs no access. |

## Using it

- **Open:** the shortcut on the desktop. It takes a few seconds.
- **Stop:** in the application, **Settings**, then **Stop the application**. It also stops by itself after 20 minutes in which nobody has used it. Nothing is lost.
- **Back up:** in the application, **Backup / Restore**. Copy your backups to a USB stick regularly.

Your data stays on this computer. It is in the folder `AppData\Local\PersonalFinanceManager` of your user folder, and backups are in `PersonalFinanceManager Backups` unless you choose another place. A backup contains your complete finances and is not encrypted.

## Updating

1. In the application, open **Settings** and press **Check for updates**. If there is a new version, the page has the link, and it can check the downloaded file for you. You can also get the new ZIP file from the person who gave you the application.
2. Make a backup.
3. Unblock and unpack the new file, exactly as above, beside the old folder.
4. Double-click **Set up** in the **new** folder. It stops the old version, finds your data, makes a safety copy, and moves the shortcut to the new version.
5. Look at your accounts. If everything is there, you can delete the folder of the old version.

If you open an older version by mistake, its setup says that your data belongs to a newer one, and changes nothing.

## Removing

Stop the application, then delete its folder and the shortcut. Your data and your backups stay. To delete the data too, press `Windows` + `R`, enter `%LOCALAPPDATA%`, and delete the folder `PersonalFinanceManager`. This cannot be undone, so keep a backup.

## If something does not work

| What you see | What to do |
|---|---|
| "Please unpack the whole ZIP file first" | You opened "Set up" inside the ZIP file. Do step 3. |
| "Windows cannot find ..." when you use the shortcut | The folder was moved, renamed or deleted. Double-click "Set up" in it again. |
| Nothing opens in the browser | Wait half a minute and use the shortcut again. Then double-click `status` in the folder `scripts\windows`: it says whether the application is running. |
| "Port 8080 is used by another program" | Another program uses the same number. Close it, or [choose another port](INSTALLATION.md#6-settings-of-this-computer). |
| "This page is not connected" or "no longer connected" | Close the page and use the shortcut. A saved bookmark does not work. |
| "This folder is synchronized by OneDrive" | You chose a folder of OneDrive for your data or backups. Choose one outside of it, because your finances would be copied to the internet. |
| "The path is too long" while unpacking, or "The filename or extension is too long" | Unpack it into a folder with a short name, such as `C:\PFM`. |
| The application does not open, and you need your data | Double-click `restore` in the folder `scripts\windows`. It shows your newest backups and asks before it changes anything. |
| Anything else | Run "Set up" again. It repairs the application and never replaces your data. |

If you ask for help, send the text of the message and the version. The folder `logs` in the data folder has details, without names or amounts. Never send your database or a backup.

More: [user guide](USER_GUIDE.md), [backups](BACKUP_RESTORE.md), [bringing your data from Quicken](MIGRATION_GUIDE.md).
