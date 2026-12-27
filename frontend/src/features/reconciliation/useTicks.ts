import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { tickEntries } from "../../api/client";
import { notify } from "../../components/Notices";

/** What a tick changes. The entries themselves stay the same, so nothing else has to be loaded again at once. */
const CHANGED = ["statement", "rows"];
/** The server takes no longer lists. */
const AT_ONCE = 500;

/**
 * The entries that the user ticks. A tick is shown at once. While one is on its way, the next ones wait, and then go
 * together, so the user can go through a long statement as fast as they like, and the last click always counts.
 */
export function useTicks(statementId: number) {
  const client = useQueryClient();
  /** What the user sees already, although the server does not know it yet. */
  const [shown, setShown] = useState<ReadonlyMap<number, boolean>>(new Map());
  const [isSending, setIsSending] = useState(false);
  const waiting = useRef(new Map<number, boolean>());
  const isRunning = useRef(false);

  async function load() {
    const isChanged = ({ queryKey }: { queryKey: readonly unknown[] }) => CHANGED.includes(String(queryKey[0]));
    await client.invalidateQueries({ refetchType: "none" });
    await client.refetchQueries({ predicate: isChanged, type: "active" });
  }

  async function send(isCleared: boolean, numbers: number[] | null) {
    if (numbers === null) await tickEntries(statementId, { is_cleared: isCleared, posting_ids: null });
    for (let from = 0; numbers !== null && from < numbers.length; from += AT_ONCE) {
      await tickEntries(statementId, { is_cleared: isCleared, posting_ids: numbers.slice(from, from + AT_ONCE) });
    }
  }

  async function run(first?: () => Promise<void>) {
    if (isRunning.current) return;
    isRunning.current = true;
    setIsSending(true);
    try {
      await first?.();
      while (waiting.current.size > 0) {
        const batch = [...waiting.current];
        waiting.current = new Map();
        for (const wanted of [true, false]) {
          await send(wanted, batch.filter(([, isTicked]) => isTicked === wanted).map(([id]) => id));
        }
        await load();
        setShown(new Map(waiting.current)); // everything else has arrived
      }
      if (first) await load();
    } catch (problem) {
      waiting.current = new Map();
      setShown(new Map());
      notify(problem as Error);
      await load();
    } finally {
      isRunning.current = false;
      setIsSending(false);
    }
  }

  return {
    shown,
    /** Not everything has arrived yet, so the difference is not the final one. */
    isSending,
    tick: (id: number, isTicked: boolean) => {
      waiting.current.set(id, isTicked);
      setShown((old) => new Map(old).set(id, isTicked));
      void run();
    },
    /** Everything that can be on this statement. */
    tickAll: (isTicked: boolean) => {
      void run(() => send(isTicked, null));
    },
  };
}
