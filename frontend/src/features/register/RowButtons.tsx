import { Check, X } from "lucide-react";
import { cn } from "../../lib/cn";

const BUTTON = "flex h-full flex-1 items-center justify-center disabled:opacity-40 aria-disabled:opacity-40 [&_svg]:size-4";

/** At the end of a row that is typed. Enter and Esc do the same. */
export function RowButtons({ isBusy = false, onSave, onCancel }: {
  isBusy?: boolean; onSave: () => void; onCancel: () => void;
}) {
  return (
    <>
      <button
        type="button"
        aria-label="Save"
        title="Save (Enter)"
        aria-disabled={isBusy || undefined}
        className={cn(BUTTON, "text-emerald-700 hover:bg-emerald-100 focus-visible:-outline-offset-2")}
        onClick={() => {
          onSave(); // without the click, which is not an argument of it
        }}
      >
        <Check aria-hidden="true" strokeWidth={2.75} />
      </button>
      <button
        type="button"
        aria-label="Cancel"
        title="Cancel (Esc)"
        aria-disabled={isBusy || undefined}
        className={cn(BUTTON, "text-red-700 hover:bg-red-100 focus-visible:-outline-offset-2")}
        onClick={() => {
          onCancel();
        }}
      >
        <X aria-hidden="true" strokeWidth={2.75} />
      </button>
    </>
  );
}
