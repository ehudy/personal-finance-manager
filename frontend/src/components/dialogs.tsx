import { createContext, type ReactElement, type ReactNode, use, useMemo, useState } from "react";
import { useLocation } from "react-router";
import { useGuard } from "./leaving";

interface Dialogs {
  open: (dialog: ReactElement) => void;
}

const Context = createContext<Dialogs | null>(null);
const CloseContext = createContext<(() => void) | null>(null);
const OpenContext = createContext(false);

/**
 * Shows the open dialog above the page. A dialog is not a part of the page, because the page changes when data is
 * loaded again: an account that was deleted in another tab must not take a half-typed form with it. A dialog also
 * keeps the record as it was when it was opened, so the server notices if it was changed since then.
 */
export function DialogHost({ children }: { children: ReactNode }) {
  const { key: place } = useLocation();
  const [opened, setOpened] = useState<{ dialog: ReactElement; place: string } | null>(null);
  if (opened !== null && opened.place !== place) setOpened(null); // the user went to another page

  const dialogs = useMemo<Dialogs>(
    () => ({
      open: (dialog) => {
        setOpened({ dialog, place });
      },
    }),
    [place],
  );
  return (
    <Context value={dialogs}>
      <OpenContext value={opened !== null}>{children}</OpenContext>
      <CloseContext
        value={() => {
          setOpened((now) => (now === opened ? null : now)); // only this dialog, never a later one
        }}
      >
        {opened?.dialog}
      </CloseContext>
    </Context>
  );
}

export function useDialogs(): Dialogs {
  const dialogs = use(Context);
  if (dialogs === null) throw new Error("There is no DialogHost around this component");
  return dialogs;
}

/** Whether a dialog is open above the page. Then the keys do not belong to the page. */
export function useIsDialogOpen(): boolean {
  return use(OpenContext);
}

/** For a dialog: closes itself. */
export function useClose(): () => void {
  const close = use(CloseContext);
  if (close === null) throw new Error("This component is not a dialog of a DialogHost");
  return close;
}

/** Like `useClose`, but not while something is being changed, because the answer belongs to this dialog. */
export function useCloseUnless(isRunning: () => boolean): () => void {
  const close = useClose();
  useGuard(isRunning);
  return () => {
    if (!isRunning()) close();
  };
}
