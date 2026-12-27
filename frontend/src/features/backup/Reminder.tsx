import { useSuspenseQuery } from "@tanstack/react-query";
import { useLocation } from "react-router";
import { downloadBackup, makeBackup, remindLater } from "../../api/client";
import { statusQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { notify } from "../../components/Notices";
import { formatDate } from "../../lib/format";
import { newEntries } from "./names";

/** Makes a backup and says how it went. It counts only after it was read back and compared with the data. */
export function useBackup() {
  const change = useChange(makeBackup);
  return {
    kind: change.isPending ? change.variables : undefined,
    make: (kind: "full" | "portable") => {
      change.start(kind, {
        onSuccess: ({ name }) => {
          notify(`The backup is complete and was checked: ${name}`);
        },
        onError: notify,
      });
    },
  };
}

/** Brings a complete backup into the downloads folder of the browser. */
export function useDownload() {
  const change = useChange(() => downloadBackup());
  return {
    isBusy: change.isPending,
    download: () => {
      change.start(undefined, {
        onSuccess: () => {
          notify("The backup was checked and handed to the browser. You find it where your downloads are.");
        },
        onError: notify,
      });
    },
  };
}

/** Above every page after ten new entries. The page for backups says the same by itself. */
export function BackupReminder() {
  const { data: { backup } } = useSuspenseQuery(statusQuery);
  const later = useChange(() => remindLater());
  const { kind, make } = useBackup();
  const { pathname } = useLocation();
  const isShown = backup.is_due && pathname !== "/backup";
  return (
    <div className={isShown ? "flex flex-wrap items-center justify-center gap-x-4 gap-y-1 border-b border-accent/20 bg-accent-soft px-4 py-1 text-slate-800" : "contents"}>
      <p aria-live="polite">
        {isShown &&
          (backup.last
            ? `${newEntries(backup.new_entries)} since the last backup on ${formatDate(backup.last.created_at)}.`
            : `${newEntries(backup.new_entries)}, and no backup yet.`)}
      </p>
      {isShown && (
        <div className="flex gap-2">
          <Button
            size="small"
            look="primary"
            isBusy={kind !== undefined}
            onClick={() => {
              make("full");
            }}
          >
            {kind === undefined ? "Back up now" : "Backing up ..."}
          </Button>
          <Button
            size="small"
            isBusy={later.isPending}
            onClick={() => {
              later.start(undefined, { onError: notify });
            }}
          >
            Remind me later
          </Button>
        </div>
      )}
    </div>
  );
}
