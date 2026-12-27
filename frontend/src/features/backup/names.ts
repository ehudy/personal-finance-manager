import type { BackupKind } from "../../api/client";

export const KINDS: Record<BackupKind, string> = { full: "Complete", portable: "Portable" };

export const newEntries = (count: number) => (count === 1 ? "1 new entry" : `${count} new entries`);
