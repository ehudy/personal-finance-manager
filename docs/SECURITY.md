# Security

The application is designed for one user on one computer. It has no login, because nothing outside the computer can reach it. Network or remote access is not supported. It would need a design of its own with authentication, authorization and encryption.

## 1. What is protected, and from whom

| Threat | Protection |
|---|---|
| Another device on the network, or the internet | The server listens only on 127.0.0.1. There is no setting to change that. A test confirms that the computer's network address does not answer. |
| A malicious website open in the same browser | Every request needs a private session key that other websites cannot read. Requests from another origin are refused. No permission is given to other sites (CORS). |
| A website that disguises its address as this computer (DNS rebinding) | Only the exact address `127.0.0.1` with the configured port is accepted. |
| Another user of the same computer | Without the session key, the page shows no data. The data folder can be opened only by its owner. On Windows this is true for the standard folder and for any folder that the application creates, but an existing folder on another drive keeps its own access rights. |
| A harmful file or text in an import | Size limits. Imported text is always displayed as text and never run. Exports to Excel and CSV cannot carry hidden formulas. |
| Financial data reaching the source repository | Four barriers: see [ARCHITECTURE.md, section 1](ARCHITECTURE.md#1-one-installation). |
| Traces in the browser | Addresses and page titles contain no names or amounts, because a browser remembers them and may synchronize its history. It is asked not to remember what is typed, and not to send it to translation, spelling or writing services. |
| A changed or malicious software package | Exact versions and checksums are locked. Interface packages may not run install scripts. Updates happen only deliberately. |

## 2. What is not protected

- **The database is not encrypted.** Anyone who can open the user's account on the computer, or who removes the disk, can read it. Turn on FileVault (macOS), BitLocker or device encryption (Windows), or disk encryption (Linux), and lock the screen.
- **Backup files are not encrypted.** Treat a USB stick with a backup like bank papers. The application warns if the backup folder is synchronized with a cloud service or on a network drive.
- **The dialog for choosing a folder** shows the names of folders and ZIP files that the user can open. It needs the session key like everything else, and shows no contents.
- **Malicious software running under the user's own account** can read the same files the user can. No local application can prevent that.
- **Browser extensions** can read every page, including this one, if you gave them that permission. Use only those you trust, or open the application in a browser profile without extensions.

## 3. The session key, without a login

1. The launcher asks the running server for a one-time key. It proves its right to ask with a secret that only the user can read, stored in the data folder.
2. The launcher opens the browser with the key behind the `#` of the address. A browser never sends that part, and the page removes it from the address at once. No key is ever written to a log.
3. The page exchanges it for a session key. The one-time key works once and expires after two minutes.
4. Every request sends the session key in a header. It is not a cookie, so other websites cannot trigger requests with it.
5. The browser keeps the session key for this one tab, so that reloading the page works. The server keeps only a checksum of it in memory. The key becomes worthless when the application stops.

On Linux, other users of the same computer can see the address for a moment while the browser is starting: see [decision A12](DECISIONS.md).

A copied address, or a link opened in another tab, shows only a short message: open the application with its shortcut. The same happens in a page that was opened before the application was started again.

## 4. Server rules

- Exact `Host` check on every request, and `Origin` and `Sec-Fetch-Site` checks on every API call.
- Every API address needs a key, except the one that exchanges the one-time key. A test goes through all of them.
- A strict content policy: scripts and styles only from the application itself, and no embedding in other pages.
- Limits on the size of requests: 1 MB, 8 MB only for the two addresses that read a file of the bank, and 28 MB only for those that read files of Quicken. A file of the bank may have 5 MB, and an Excel file is refused if it unpacks to more than 100 MB.
- The server does not publish a description of its API.
- There are only two outgoing connections, and each is made only when the user presses its button. Both check the certificate, follow no redirection to another site, and name only "personal-finance-manager" as the program that asks:

  | Button | Asks | Sends |
  |---|---|---|
  | Get rates | The Bank of Israel | Currencies and dates |
  | Check for updates | GitHub | The public name of this project. Not even the installed version. |

- The application never downloads or runs a new version by itself. The page compares a file that the user has downloaded with the checksum published by GitHub, without sending or opening it. Links to files are shown only if they lead to GitHub.
- The setup refuses to work with a database of a newer, incompatible version, before it stops or changes anything.

## 5. No telemetry

No analytics, crash reporting or usage tracking. FastAPI brings in a package named `opentelemetry-api`. It defines an interface and sends nothing by itself. A test fails if a package that can send data appears in the locked list.

## 6. Tests

- The network address of the computer does not answer.
- A wrong `Host`, a foreign `Origin` and a missing session key are each refused, on every address.
- A one-time key works once and expires.
- The log contains no keys, payees, amounts or account names.
- The commit check refuses a database, a backup, a Quicken file and a spreadsheet, also when renamed, and the path of the developer's home folder.
- Looking for a new version sends nothing about the user, and accepts only an answer that leads to GitHub.
- In a real browser: names that contain program code are shown as text, no address or title contains a name, and the fields are closed to spelling, translation and writing services.

## 7. Reporting a problem

If you find a security problem, please do not describe it in a public issue. [Report it privately](https://github.com/ehudy/personal-finance-manager/security/advisories/new) instead: on GitHub, open **Security** and press **Report a vulnerability**. Only the maintainer can read it. Describe the problem with invented data, and never send a database or a backup.

Only the newest version receives corrections.
