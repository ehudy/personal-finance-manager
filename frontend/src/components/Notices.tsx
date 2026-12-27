import { X } from "lucide-react";
import { useSyncExternalStore } from "react";
import { cn } from "../lib/cn";
import { IconButton } from "./Button";
import { ProblemBox } from "./ProblemBox";

interface Notice {
  id: number;
  content: string | Error;
}

const SECONDS = 6;
let notices: readonly Notice[] = [];
let lastId = 0;
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) notices = [];
  };
}

function replace(next: readonly Notice[]) {
  notices = next;
  for (const listener of listeners) listener();
}

function dismiss(id: number) {
  replace(notices.filter((notice) => notice.id !== id));
}

/** Says in the corner of the screen what happened. A problem stays until the user closes it. */
export function notify(content: string | Error): void {
  lastId += 1;
  const id = lastId;
  replace([...notices.slice(-3), { id, content }]);
  if (typeof content === "string") setTimeout(dismiss, SECONDS * 1000, id);
}

export function Notices() {
  const current = useSyncExternalStore(subscribe, () => notices);
  return (
    // An open dialog hides everything from a screen reader and the mouse, except what has these two properties.
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-auto fixed right-4 bottom-4 z-50 flex w-90 max-w-[calc(100vw-2rem)] flex-col gap-2"
    >
      {current.map(({ id, content }) => (
        <div key={id} className="relative">
          {typeof content === "string" ? (
            <p className="rounded-md bg-slate-800 py-2 pr-10 pl-3 text-white shadow-lg">{content}</p>
          ) : (
            <ProblemBox problem={content} className="pr-10 shadow-lg" />
          )}
          <IconButton
            label="Close"
            className={cn(
              "absolute top-1 right-1",
              typeof content === "string" && "text-slate-300 enabled:hover:bg-slate-700 enabled:hover:text-white",
            )}
            onClick={() => {
              dismiss(id);
            }}
          >
            <X />
          </IconButton>
        </div>
      ))}
    </div>
  );
}
