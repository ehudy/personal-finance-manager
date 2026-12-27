import { useSuspenseQuery } from "@tanstack/react-query";
import { ArchiveRestore, Download, FileText, FolderOpen, Save } from "lucide-react";
import { type BackupPreview, type BackupState, changeBackupFolder, checkBackup, downloadFile } from "../../api/client";
import { backupsQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { Menu } from "../../components/Menu";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { Section } from "../../components/Section";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_MENU, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDateTime, formatSize } from "../../lib/format";
import { BackupFileDialog, BackupFolderDialog } from "./FolderDialog";
import { KINDS, newEntries } from "./names";
import { useBackup, useDownload } from "./Reminder";
import { RestoreDialog } from "./RestoreDialog";

function LastBackup({ reminder: { last, new_entries, is_due } }: Pick<BackupState, "reminder">) {
  const since = new_entries === 0 ? "Nothing new since then." : `${newEntries(new_entries)} since then.`;
  return (
    <p className={cn("mb-3", is_due && "rounded-md border border-amber-300 bg-amber-50 px-3 py-2")}>
      {last ? (
        <>
          Last backup: {formatDateTime(last.created_at)}, {KINDS[last.kind].toLowerCase()},{" "}
          {formatSize(last.size_bytes)}. {since}
        </>
      ) : (
        `There is no backup yet. ${new_entries === 0 ? "" : `${newEntries(new_entries)}.`}`
      )}
    </p>
  );
}

function BackUp({ reminder }: Pick<BackupState, "reminder">) {
  const { kind, make } = useBackup();
  const { isBusy, download } = useDownload();
  const isBackingUp = kind !== undefined || isBusy;
  return (
    <Section title="Back up">
      <LastBackup reminder={reminder} />
      <dl className="grid grid-cols-[max-content_1fr] items-center gap-x-4 gap-y-2">
        <dt>
          <Button look="primary" className="w-full" isBusy={isBackingUp} onClick={() => { make("full"); }}>
            <Save aria-hidden="true" />
            {kind === "full" ? "Backing up ..." : "Back up now"}
          </Button>
        </dt>
        <dd>The complete database, into the backup folder. This is the usual backup.</dd>
        <dt>
          <Button className="w-full" isBusy={isBackingUp} onClick={download}>
            <Download aria-hidden="true" />
            {isBusy ? "Preparing ..." : "Download backup"}
          </Button>
        </dt>
        <dd>The same complete backup, but through the browser into your downloads.</dd>
        <dt>
          <Button className="w-full" isBusy={isBackingUp} onClick={() => { make("portable"); }}>
            <FileText aria-hidden="true" />
            {kind === "portable" ? "Backing up ..." : "Portable backup"}
          </Button>
        </dt>
        <dd>The same data as text that other programs can read too. Make one from time to time, for the far future.</dd>
      </dl>
      <p className="mt-3 text-slate-600">
        Every backup is read back and compared with your data before it counts. Both kinds can be restored on a Mac and
        on Windows. A backup contains your complete finances and is not encrypted, so keep it as safe as your bank
        papers.
      </p>
    </Section>
  );
}

function BackupFolder({ state }: { state: BackupState }) {
  const dialogs = useDialogs();
  const change = useChange(() => changeBackupFolder(null));
  return (
    <Section title="Backup folder">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <bdi dir="ltr" className="min-w-0 break-all select-all">
          {state.folder}
        </bdi>
        <Button size="small" onClick={() => { dialogs.open(<BackupFolderDialog />); }}>
          Change ...
        </Button>
        {!state.is_usual_folder && (
          <Button size="small" isBusy={change.isPending} onClick={() => { change.start(undefined, { onError: notify }); }}>
            Use the usual folder
          </Button>
        )}
      </div>
      {!state.is_there && (
        <p className="mt-2 text-slate-600">
          {state.is_usual_folder
            ? "This folder is created with the first backup."
            : "This folder is not there now. If it is on another drive, connect the drive."}
        </p>
      )}
      {state.warnings.length > 0 && (
        <ul className="mt-2 space-y-1 rounded-md border border-amber-300 bg-amber-50 px-3 py-2">
          {state.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function Restore({ files }: Pick<BackupState, "files">) {
  const dialogs = useDialogs();
  const check = useChange(checkBackup);
  const copy = useChange(downloadFile);
  const show = (preview: BackupPreview) => {
    dialogs.open(<RestoreDialog preview={preview} />);
  };
  return (
    <Section
      title="Restore"
      actions={
        <Button onClick={() => { dialogs.open(<BackupFileDialog onChecked={show} />); }}>
          <FolderOpen aria-hidden="true" />
          Choose another file ...
        </Button>
      }
    >
      <p role="status" className="mb-2 text-slate-600">
        {check.isPending
          ? "Checking the backup ..."
          : copy.isPending
            ? "Preparing the download ..."
            : files.length === 0
            ? "There are no backups in the backup folder."
            : "Before anything is replaced, you see what is in the backup."}
      </p>
      {files.length > 0 && (
        <table className={TABLE}>
          <thead>
            <tr>
              <th className={cn(HEAD, "w-40")}>Date</th>
              <th className={cn(HEAD, "w-24")}>Kind</th>
              <th className={HEAD}>File</th>
              <th className={cn(HEAD, "w-24 text-right")}>Size</th>
              <th className={HEAD_MENU}>
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {files.map((file) => (
              <tr key={file.path} className={BODY_ROW}>
                <td className={cn(CELL, "tabular-nums")}>{formatDateTime(file.changed_at)}</td>
                <td className={CELL}>{file.kind === null ? "Unknown" : KINDS[file.kind]}</td>
                <td className={cn(CELL, "break-all")}>
                  <bdi>{file.name}</bdi>
                </td>
                <td className={cn(CELL, NUMBER)}>{formatSize(file.size_bytes)}</td>
                <td className={CELL_MENU}>
                  <Menu
                    label={`Actions for ${file.name}`}
                    items={[
                      {
                        label: "Restore ...", icon: ArchiveRestore,
                        onSelect: () => { check.start(file.path, { onSuccess: show, onError: notify }); },
                      },
                      {
                        label: "Download", icon: Download,
                        onSelect: () => {
                          copy.start(file, {
                            onSuccess: () => { notify("The backup was handed to the browser. You find it where your downloads are."); },
                            onError: notify,
                          });
                        },
                      },
                    ]}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Section>
  );
}

export function BackupPage() {
  const { data: state } = useSuspenseQuery(backupsQuery);
  return (
    <Page title="Backup / Restore" help="backups">
      <BackUp reminder={state.reminder} />
      <BackupFolder state={state} />
      <Restore files={state.files} />
    </Page>
  );
}
