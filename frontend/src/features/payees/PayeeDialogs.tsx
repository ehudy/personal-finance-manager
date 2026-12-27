import { useSuspenseQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useState } from "react";
import { changePayee, createPayee, deleteAlias, mergePayees, type Payee } from "../../api/client";
import { payeesQuery, useChange } from "../../api/queries";
import { Button, IconButton } from "../../components/Button";
import { Dialog, DialogBody, DialogButtons, DialogProblem } from "../../components/Dialog";
import { useClose, useCloseUnless } from "../../components/dialogs";
import { TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { notify } from "../../components/Notices";
import { useForm } from "../../components/useForm";
import { quoted } from "../../lib/names";
import { findPayees, MOST_SHOWN } from "./search";

/** The names under which a payee is also known, because other payees were merged into it. */
function OtherNames({ payee }: { payee: Payee }) {
  const { data: payees } = useSuspenseQuery(payeesQuery);
  const aliases = payees.find(({ id }) => id === payee.id)?.aliases ?? [];
  const remove = useChange(deleteAlias);
  if (aliases.length === 0) return null;
  return (
    <div>
      <p className="font-medium text-slate-700">Other names</p>
      <ul className="mt-0.5 max-h-48 overflow-y-auto rounded-md border border-slate-200">
        {aliases.map(({ id, name }) => (
          <li key={id} className="flex items-center justify-between gap-2 pl-2">
            <bdi className="min-w-0">{name}</bdi>
            <IconButton
              label={`Forget the other name ${name}`}
              isBusy={remove.isPending}
              onClick={() => {
                remove.start(id, { onError: notify });
              }}
            >
              <X />
            </IconButton>
          </li>
        ))}
      </ul>
      <p className="mt-0.5 text-sm text-slate-500">
        If you type one of these, this payee is used. Removing one takes effect immediately and changes no entry.
      </p>
    </div>
  );
}

/** Creates a payee, or changes the given one. */
export function PayeeDialog({ payee }: { payee?: Payee }) {
  const close = useClose();
  const form = useForm({
    initial: { name: payee?.name ?? "" },
    read: ({ name }) => (name.trim() === "" ? { errors: { name: "Enter a name." } } : { fields: { name } }),
    send: async ({ name }: { name: string }) => {
      if (payee) await changePayee(payee.id, { name, is_active: payee.is_active, version: payee.version });
      else await createPayee({ name, is_active: true });
    },
    onSaved: () => {
      close();
      notify(payee ? "The payee was changed." : "The payee was created.");
    },
  });
  return (
    <FormDialog title={payee ? "Edit payee" : "New payee"} submitLabel={payee ? "Save" : "Create"} form={form}>
      <TextField
        label="Name"
        {...form.text("name")}
        hint={payee && "A new name also appears in all existing entries of this payee."}
      />
      {payee && <OtherNames payee={payee} />}
    </FormDialog>
  );
}

/** Moves everything of a payee to another one. Not a form, because Enter in the search must not merge anything. */
export function MergeDialog({ payee }: { payee: Payee }) {
  const close = useClose();
  const { data: payees } = useSuspenseQuery(payeesQuery);
  const [search, setSearch] = useState("");
  const [chosenId, setChosenId] = useState<number | null>(null);
  const found = findPayees(
    payees.filter(({ id }) => id !== payee.id),
    search,
  );
  const target = found.shown.find(({ id }) => id === chosenId);
  const merge = useChange((into: Payee) =>
    mergePayees(payee.id, { version: payee.version, into_id: into.id, into_version: into.version }),
  );
  const cancel = useCloseUnless(merge.isRunning);

  function start() {
    if (target === undefined) return;
    merge.start(target, {
      onSuccess: ({ moved_transactions: moved }) => {
        close();
        const entries = moved === 0 ? "It had no entries." : `${moved === 1 ? "1 entry was" : `${moved} entries were`} moved.`;
        notify(`${quoted(payee.name)} is now another name of ${quoted(target.name)}. ${entries}`);
      },
    });
  }

  return (
    <Dialog title="Merge into another payee" onClose={cancel}>
      <DialogBody>
        <p>
          All entries of <bdi className="font-semibold">{payee.name}</bdi> move to the payee that you choose. The name is
          kept as another name of that payee, so it is still recognized. This cannot be undone.
        </p>
        <div className="mt-3 space-y-3">
          <TextField label="Search" value={search} onChange={setSearch} />
          <fieldset>
            <legend className="mb-0.5 font-medium text-slate-700">Merge into</legend>
            <div className="h-44 overflow-y-auto rounded-md border border-edge py-1">
              {found.shown.map(({ id, name, is_active }) => (
                <label key={id} className="flex gap-2 px-2 py-0.5 hover:bg-accent-soft/60 has-checked:bg-accent-soft">
                  <input
                    type="radio"
                    name="target"
                    className="accent-accent"
                    checked={id === chosenId}
                    onChange={() => {
                      setChosenId(id);
                    }}
                  />
                  <span className="min-w-0">
                    <bdi>{name}</bdi>
                    {!is_active && <span className="ml-2 text-slate-500">inactive</span>}
                  </span>
                </label>
              ))}
              {found.count === 0 && <p className="px-2 text-slate-500">No payee was found.</p>}
            </div>
            {found.count > found.shown.length && (
              <p className="mt-0.5 text-sm text-slate-500">
                The first {MOST_SHOWN} of {found.count}. Search to see others.
              </p>
            )}
          </fieldset>
        </div>
      </DialogBody>
      <DialogProblem problem={merge.error} />
      <DialogButtons>
        <Button onClick={cancel}>Cancel</Button>
        <Button look="primary" disabled={target === undefined} isBusy={merge.isPending} onClick={start}>
          Merge
        </Button>
      </DialogButtons>
    </Dialog>
  );
}
