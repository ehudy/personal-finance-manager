import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { EntryFields } from "../../api/client";
import { DialogHost, useClose } from "../../components/dialogs";
import { FormDialog } from "../../components/FormDialog";
import { discardDraft } from "./drafts";
import { type Field as FieldName, isEmpty, isSame } from "./entry";
import { EntryParts } from "./EntryParts";
import { useSaving } from "./save";
import { type EntryState, refused, useEntry } from "./useEntry";

interface EntryDialogProps {
  initial: EntryState;
  /** If it is neither simply a new entry nor an existing one. */
  title?: string;
  /** It was opened from a row with the same text. The text is still there after closing the window. */
  isInRow?: boolean;
  /** Where the keyboard begins, if the user has chosen a field. */
  field?: FieldName | null;
  onSaved: (transactionId: number, fields: EntryFields) => void;
}

/** Where the keyboard begins otherwise. Someone who has already typed the amount wants to divide it. */
function firstField({ target, entry }: EntryState, isInRow: boolean): FieldName {
  if (target === null && !isInRow && isEmpty(entry)) return "account";
  if (entry.outgoing + entry.incoming !== "") return "side";
  return entry.payee === "" ? "payee" : "outgoing";
}

/** An entry with all its details. */
function EntryForm({ initial, title, isInRow = false, field = null, onSaved }: EntryDialogProps) {
  const client = useQueryClient();
  const close = useClose();
  const [state, setState] = useState(initial);
  const [refusals, setRefusals] = useState(Object.keys(initial.mistakes).length);
  const { save, isSaving } = useSaving();
  const editor = useEntry(state, (update) => {
    if (!isSaving) setState(update); // what is typed now could no longer be saved
  });
  const { id, accountId, entry, target } = state;
  const hasChanged = isInRow ? !isSame(entry, initial.entry) : editor.hasChanged;

  async function submit() {
    const result = editor.read();
    if ("mistakes" in result) {
      setRefusals((count) => count + 1);
      return;
    }
    const { fields } = result;
    try {
      onSaved(await save({ id, accountId, target, entry, fields }), fields);
      close();
    } catch (problem) {
      setState((old) => refused(old, problem as Error));
      setRefusals((count) => count + 1);
    }
  }

  return (
    <FormDialog
      title={title ?? (target === null ? "New entry" : "Edit entry")}
      className="w-220"
      help="entering-transactions#splits"
      form={{
        refusals,
        submit: () => void submit(),
        isChanged: hasChanged || accountId !== initial.accountId,
        isSaving,
        problem: state.problem,
      }}
      onDiscard={() => {
        if (!isInRow) void discardDraft(client, id);
      }}
    >
      <EntryParts state={state} editor={editor} first={field ?? firstField(initial, isInRow)} />
    </FormDialog>
  );
}

export function EntryDialog(props: EntryDialogProps) {
  return (
    // A window for a new category can open above this one.
    <DialogHost>
      <EntryForm {...props} />
    </DialogHost>
  );
}
