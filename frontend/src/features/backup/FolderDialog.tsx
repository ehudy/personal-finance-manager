import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowUp, FileArchive, Folder, FolderPlus, HardDrive } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useState } from "react";
import { type BackupPreview, changeBackupFolder, checkBackup, createFolder } from "../../api/client";
import { folderQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { Dialog, DialogBody, DialogButtons, DialogProblem } from "../../components/Dialog";
import { useClose, useCloseUnless } from "../../components/dialogs";
import { TextField } from "../../components/fields";
import { notify } from "../../components/Notices";
import { formatDateTime, formatSize } from "../../lib/format";

const ITEM = "flex w-full items-center gap-2 rounded px-2 py-0.5 text-left hover:bg-accent-soft/60 disabled:opacity-50";

/** The up and down arrow keys go through the list, like in the file window of the computer. */
function moveInList(event: KeyboardEvent<HTMLElement>) {
  const step = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
  const items = [...event.currentTarget.querySelectorAll<HTMLElement>("button:enabled")];
  const from = items.findIndex((item) => item === event.target);
  if (step === 0 || from === -1) return;
  event.preventDefault();
  items[from + step]?.focus();
}

interface BrowserProps {
  title: string;
  /** What is chosen: a folder, or a backup in one. */
  wants: "folder" | "file";
  isBusy: boolean;
  problem: Error | null;
  onChoose: (path: string) => void;
  onCancel: () => void;
  children: ReactNode;
}

/** Looks around on the disks of this computer. A browser itself would never tell the address of a file. */
function FolderBrowser({ title, wants, isBusy, problem, onChoose, onCancel, children }: BrowserProps) {
  const [path, setPath] = useState<string | null>(null);
  const [typed, setTyped] = useState<string | null>(null);
  const [newName, setNewName] = useState<string | null>(null);
  const { data, error, isFetching } = useQuery({ ...folderQuery(path), placeholderData: keepPreviousData });
  const creation = useChange(createFolder);
  const open = (to: string) => {
    setPath(to);
    setTyped(null);
    setNewName(null);
  };
  const create = () => {
    if (data === undefined || newName === null) return;
    creation.start({ parent: data.path, name: newName }, { onSuccess: (folder) => { open(folder.path); } });
  };

  return (
    <Dialog title={title} onClose={onCancel} className="w-180">
      <DialogBody>
        {children}
        <TextField
          label="Folder"
          value={typed ?? data?.path ?? ""}
          onChange={setTyped}
          onKeyDown={(event) => {
            if (event.key === "Enter" && typed !== null) open(typed);
          }}
        />
        <div className="mt-2 flex gap-3">
          <ul aria-label="Places" className="w-44 shrink-0" onKeyDown={moveInList}>
            {data?.places.map((place) => (
              <li key={place.path}>
                <button type="button" className={ITEM} onClick={() => { open(place.path); }}>
                  <HardDrive aria-hidden="true" className="size-4 shrink-0 text-slate-500" />
                  <bdi className="truncate">{place.name}</bdi>
                </button>
              </li>
            ))}
          </ul>
          <ul
            aria-label="Contents"
            aria-busy={isFetching}
            className="h-64 min-w-0 flex-1 overflow-y-auto rounded-md border border-slate-300 p-1"
            onKeyDown={moveInList}
          >
            {data?.parent != null && (
              <li>
                <button type="button" className={ITEM} onClick={() => { open(data.parent ?? data.path); }}>
                  <ArrowUp aria-hidden="true" className="size-4 shrink-0 text-slate-500" />
                  One folder up
                </button>
              </li>
            )}
            {data?.folders.map((folder) => (
              <li key={folder.path}>
                <button type="button" className={ITEM} onClick={() => { open(folder.path); }}>
                  <Folder aria-hidden="true" className="size-4 shrink-0 text-amber-600" />
                  <bdi className="truncate">{folder.name}</bdi>
                </button>
              </li>
            ))}
            {wants === "file" &&
              data?.backups.map((file) => (
                <li key={file.path}>
                  <button type="button" className={ITEM} aria-disabled={isBusy || undefined} onClick={() => { onChoose(file.path); }}>
                    <FileArchive aria-hidden="true" className="size-4 shrink-0 text-accent" />
                    <bdi className="min-w-0 flex-1 truncate">{file.name}</bdi>
                    <span className="shrink-0 text-sm text-slate-500">
                      {formatDateTime(file.changed_at)}, {formatSize(file.size_bytes)}
                    </span>
                  </button>
                </li>
              ))}
            {wants === "file" && data?.backups.length === 0 && (
              <li className="px-2 py-1 text-slate-500">There are no backups in this folder.</li>
            )}
          </ul>
        </div>
        {newName !== null && (
          <div className="mt-2 flex items-end gap-2">
            <div className="flex-1">
              <TextField
                label="Name of the new folder"
                autoFocus
                value={newName}
                onChange={setNewName}
                onKeyDown={(event) => {
                  if (event.key === "Enter") create();
                }}
              />
            </div>
            <Button isBusy={creation.isPending} onClick={create}>
              Create
            </Button>
          </div>
        )}
      </DialogBody>
      <DialogProblem problem={error ?? creation.error ?? problem} />
      <DialogButtons>
        {wants === "folder" && newName === null && (
          <Button className="mr-auto" onClick={() => { setNewName(""); }}>
            <FolderPlus aria-hidden="true" />
            New folder
          </Button>
        )}
        <Button onClick={onCancel}>Cancel</Button>
        {wants === "folder" && (
          <Button
            look="primary"
            isBusy={isBusy || isFetching || data === undefined || error !== null}
            onClick={() => {
              if (data !== undefined && !isFetching && error === null) onChoose(data.path);
            }}
          >
            Use this folder
          </Button>
        )}
      </DialogButtons>
    </Dialog>
  );
}

/** Where the backups go from now on. */
export function BackupFolderDialog() {
  const close = useClose();
  const change = useChange(changeBackupFolder);
  const cancel = useCloseUnless(change.isRunning);
  return (
    <FolderBrowser
      title="Choose the backup folder"
      wants="folder"
      isBusy={change.isPending}
      problem={change.error}
      onCancel={cancel}
      onChoose={(folder) => {
        change.start(folder, {
          onSuccess: () => {
            close();
            notify("Backups go to this folder from now on. The earlier ones stay where they are.");
          },
        });
      }}
    >
      <p className="mb-3">A USB drive is best, because it survives when this computer is lost or its disk fails.</p>
    </FolderBrowser>
  );
}

/** A backup that is somewhere else, for example on a drive from another computer. */
export function BackupFileDialog({ onChecked }: { onChecked: (preview: BackupPreview) => void }) {
  const check = useChange(checkBackup);
  const cancel = useCloseUnless(check.isRunning);
  return (
    <FolderBrowser
      title="Choose a backup"
      wants="file"
      isBusy={check.isPending}
      problem={check.error}
      onCancel={cancel}
      onChoose={(path) => {
        check.start(path, { onSuccess: onChecked });
      }}
    >
      <p role="status" className="mb-3">
        {check.isPending ? "Checking the backup ..." : "Nothing is replaced yet. First you see what is in the backup."}
      </p>
    </FolderBrowser>
  );
}
