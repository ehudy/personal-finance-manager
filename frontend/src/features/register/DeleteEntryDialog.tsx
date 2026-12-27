import { deleteEntry, type Row } from "../../api/client";
import { DeleteDialog } from "../../components/DeleteDialog";
import { quoted } from "../../lib/names";
import { registersOf } from "./rowMenu";
import { describeRow } from "./Shown";
import { type Sides, withoutBrackets } from "./sides";

interface DeleteEntryDialogProps {
  row: Row;
  sides: Sides;
  /** The account whose register the user sees. */
  shownIn?: number;
  onDeleted: () => void;
}

/** Asks before an entry goes to the recycle bin. It can disappear from more than one register. */
export function DeleteEntryDialog({ row, sides, shownIn, onDeleted }: DeleteEntryDialogProps) {
  const others = registersOf(row, shownIn).map((id) =>
    quoted(withoutBrackets(sides.name({ category_id: null, account_id: id }))),
  );
  return (
    <DeleteDialog what="entry" name={describeRow(row)} isRecycled send={(confirmed) => deleteEntry(row, confirmed)} onDeleted={onDeleted}>
      {shownIn !== undefined && others.length > 0 && (
        <p className="mt-2">It also disappears from the register of {others.join(" and ")}.</p>
      )}
    </DeleteDialog>
  );
}
