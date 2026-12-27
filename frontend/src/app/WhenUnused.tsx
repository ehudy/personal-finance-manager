import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ApiProblem, stillHere } from "../api/client";
import { timeLeftQuery, useChange } from "../api/queries";
import { Button } from "../components/Button";
import { Dialog, DialogBody, DialogButtons, DialogProblem } from "../components/Dialog";

/** What a person does. A page that loads its data again by itself does none of this. */
const EVENTS = ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"] as const;
/** Not every movement of the mouse is told, but the last one always is. */
const PAUSE = 30_000;
/** How many seconds before the end the user is asked. */
const NOTICE = 60;

/** Tells the server that somebody is here. All open pages do, so it knows when nobody uses any of them. */
function useReports(isPaused: boolean) {
  const client = useQueryClient();
  useEffect(() => {
    if (isPaused) return;
    let isUsed = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let place = "";
    const report = () => {
      isUsed = false;
      timer = setTimeout(() => {
        timer = null;
        if (isUsed) report();
      }, PAUSE);
      stillHere().then(
        (left) => {
          client.setQueryData(timeLeftQuery.queryKey, left);
        },
        () => null, // the status, which is asked regularly, says what is wrong
      );
    };
    const listener = (event: Event) => {
      if (event instanceof MouseEvent && event.type === "pointermove") {
        // Browsers also send this when the page moves below a mouse that lies still.
        const now = `${event.screenX} ${event.screenY}`;
        const hasMoved = place !== "" && place !== now;
        place = now;
        if (!hasMoved) return;
      }
      if (timer === null) report();
      else isUsed = true;
    };
    for (const name of EVENTS) window.addEventListener(name, listener, { capture: true, passive: true });
    return () => {
      for (const name of EVENTS) window.removeEventListener(name, listener, { capture: true });
      if (timer !== null) clearTimeout(timer);
    };
  }, [client, isPaused]);
}

/** The seconds that are left, counted down between two answers of the server. */
function useCountdown(left: number, since: number): number {
  const [now, setNow] = useState(since);
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(Date.now());
    }, 1000);
    return () => {
      clearInterval(timer);
    };
  }, []);
  return Math.max(0, Math.round(left - Math.max(0, now - since) / 1000));
}

function Warning({ left, since }: { left: number; since: number }) {
  const seconds = useCountdown(left, since);
  const go = useChange(stillHere);
  const proceed = () => {
    go.start(undefined);
  };
  return (
    <Dialog title="Are you still there?" onClose={proceed}>
      <DialogBody>
        <p>
          Nobody has used the application for a while, so it stops in{" "}
          <span className="font-semibold tabular-nums">{seconds}</span> {seconds === 1 ? "second" : "seconds"}.
        </p>
        <p className="mt-2">
          Everything that you have saved is safe. What you are typing into a register is kept as well, and offered again
          when you open the application the next time.
        </p>
      </DialogBody>
      <DialogProblem problem={go.error} />
      <DialogButtons>
        <Button look="primary" isBusy={go.isPending} onClick={proceed}>
          Continue working
        </Button>
      </DialogButtons>
    </Dialog>
  );
}

function Ended() {
  const [isShown, setIsShown] = useState(true);
  const close = () => {
    setIsShown(false);
  };
  return (
    isShown && (
      <Dialog title="The application has stopped" onClose={close}>
        <DialogBody>
          <p>Nobody has used it for a while. Your data is safe.</p>
          <p className="mt-2">
            To continue, open the application again in the same way as before. You can close this page. After how many
            minutes it stops is set in Settings.
          </p>
        </DialogBody>
        <DialogButtons>
          <Button onClick={close}>Close</Button>
        </DialogButtons>
      </Dialog>
    )
  );
}

/** Asks before the application stops because nobody uses it. It stands above every other window, and closes none. */
export function WhenUnused() {
  const { data, error, dataUpdatedAt } = useQuery(timeLeftQuery);
  const left = data?.seconds_left ?? null;
  const isSoon = left !== null && left <= NOTICE;
  useReports(isSoon); // moving the mouse to the button is not an answer yet
  if (!isSoon) return null;
  if (error instanceof ApiProblem && error.code === "not_running") return <Ended />;
  return <Warning left={left} since={dataUpdatedAt} />;
}
