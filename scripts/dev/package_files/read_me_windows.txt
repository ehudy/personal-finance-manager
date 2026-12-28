Personal Finance Manager {version}
For 64-bit Windows 10 or 11

Automated tests have run this package on Windows, but nobody has installed it by
hand on a real Windows computer yet. Please report whatever looks wrong.


INSTALL OR UPDATE

1. Move this whole folder to a place where it can stay, for example directly
   into your user folder. Not into OneDrive, and not onto a USB stick.
2. Double-click "Set up". It creates a shortcut on the desktop and opens the
   application in your browser. Keep this folder: the application is in it.

If Windows says that it protected your computer:
   Choose "More info", then "Run anyway". This appears because the application
   has no paid certificate. Do this only if you got this file from somebody you
   trust.

To update: Settings, "Check for updates" in the application. Then unpack the new
version beside the old one and double-click its "Set up". Your data is kept.
Then you can delete the folder of the old version.

More help, also with warnings: docs\INSTALL_WINDOWS.md. It opens with Notepad.


TRY IT WITH INVENTED DATA

Double-click "Demo". The first time takes about 15 seconds.
The demo never touches your own data.


STOP

In the application: Settings, "Stop the application".
It also stops by itself after 20 minutes in which nobody has used it. Settings
has other times, or never. To go on, open it again in the same way as always.


BRING YOUR DATA FROM QUICKEN

In Quicken: File, Export, QIF File, with all accounts and all dates.
Here: Import / Export, "Import from Quicken". Nothing is saved before you have
seen what was found. Until now, this was tried with invented files and one small
export of a real Quicken 2004, so keep using Quicken until all balances agree.
More is in the application under Help.


BEGIN AGAIN WITH NO DATA

In the application: Settings, "Danger zone". It makes a complete backup first.


UNINSTALL

Stop it, then delete this folder and the shortcut on the desktop.
Your data stays in
   AppData\Local\PersonalFinanceManager
in your user folder, and your backups stay where you chose to keep them.


IF THE APPLICATION DOES NOT OPEN, AND YOU NEED A BACKUP

Open the folder "scripts", then "windows", and double-click "restore".
