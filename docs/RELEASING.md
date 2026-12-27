# Versions and releases

## 1. Version numbers

The project uses [semantic versioning](https://semver.org). The number is written once, in `backend/src/pfm/version.py`. The release tool copies it to the other files, and a test fails if they differ.

| Part | Changes when |
|---|---|
| First | An older backup can no longer be restored. 1.0.0 follows when the application has been used on Windows and with a real history from Quicken. |
| Second | There are new functions |
| Third | There are only corrections |

Three other numbers are independent of it: the database version (set by the migrations), the format of backup files, and the format of `config.toml`.

## 2. What a release consists of

| File | For |
|---|---|
| `personal-finance-manager-VERSION-windows-x86_64.zip` | Windows |
| `personal-finance-manager-VERSION-macos-aarch64.dmg` | Macs with an Apple processor |
| `personal-finance-manager-VERSION-macos-x86_64.dmg` | Macs with an Intel processor |
| `personal-finance-manager-VERSION.tar.gz` | Linux: the source with the finished interface |
| `SHA256SUMS.txt` | The checksums of all four |

They are uploaded to a release on GitHub and never committed. `dist/` is ignored by Git, and so are files with these endings.

**The names must stay as they are,** because the application looks for them when it checks for updates. The tag of the release is `v` and the version.

A package contains the released application without tests and tools, and a complete Python with the packages of `uv.lock`. All three packages are made on a Mac.

## 3. Making a release

1. Finish the changes, with tests, documents and a section in `CHANGELOG.md`. That section becomes the text of the release.
2. Set the version. If a package was added or updated, write the list of licenses again:

   ```bash
   uv run --directory backend python ../scripts/dev/release.py version 0.17.0
   ```

   ```bash
   uv run --directory backend python ../scripts/dev/notices.py
   ```

3. Run all checks, and commit when they pass:

   ```bash
   uv run --directory backend python ../scripts/dev/check.py
   ```

4. Make all files of the release. It takes about a minute, and they are in `dist/release-VERSION`. Nothing is published:

   ```bash
   uv run --directory backend python ../scripts/dev/package.py --release
   ```

   The tool refuses to work if there are uncommitted changes, if the versions differ, if the changelog has no section for the version, or if a package contains the path of a folder of this computer.

5. Try the package for this computer: install it over the version before, and look at the data.
6. Mark the commit, and send both to GitHub:

   ```bash
   git tag -a v0.17.0 -m "Version 0.17.0"
   ```

   ```bash
   git push origin main v0.17.0
   ```

7. Make a draft of the release. In the browser: **Releases**, **Draft a new release**, choose the tag, paste `RELEASE_NOTES.md`, and add the five other files. Or with GitHub's own tool:

   ```bash
   gh release create v0.17.0 --draft --title "Version 0.17.0" --notes-file dist/release-0.17.0/RELEASE_NOTES.md dist/release-0.17.0/personal-finance-manager-* dist/release-0.17.0/SHA256SUMS.txt
   ```

8. Compare the checksums that GitHub shows beside the files with `SHA256SUMS.txt`. Then press **Publish release**. Do not mark it as a pre-release, because the application does not look for those.
9. In the installed application, press **Check for updates** in **Settings**. It must find the new version.

A published file is never replaced. If something is wrong with it, make a new version.

## 4. What an update does

This is the update of an installation made with Git:

1. It downloads the new version, shows both version numbers and asks for confirmation.
2. It stops the application, so that nothing can change the data.
3. It makes a safety copy of the database with SQLite's own backup function and checks it: structure, links, and the number of rows in every table.
4. It switches to the new version and installs its exact packages.
5. If the database needs changes, they are made on another copy. The result is checked and then takes the place of the original in one step.
6. It starts the new version and checks its health.
7. If any step fails, or you press Ctrl+C, the previous version, its packages and its database return.

With a package or an archive, the setup of the new version stops the old one. Steps 3 and 5 are the same, because they run whenever a newer version opens an older database. An older version refuses a newer database before it stops or changes anything.

What to do after a failed update, and how to go back to an older version, is in [BACKUP_RESTORE.md, section 7](BACKUP_RESTORE.md#7-after-a-failed-update-or-with-a-damaged-database).

## 5. Where the application looks for new versions

`REPOSITORY` in `backend/src/pfm/version.py` holds the project on GitHub as `owner/name`. It is part of every package, so it must be right before the files of a release are made. If it is empty, **Check for updates** says that there is no address yet. Whoever publishes own versions of the project changes this line. One user can change it with `repository` in `config.toml`.

## 6. The branch `release`

`release.py branch` adds a version with the finished interface to a local branch named `release`. With it, somebody could install with Git and without Node.js. It is optional, and because it contains generated files, it is not published.
