import { useSuspenseQuery } from "@tanstack/react-query";
import { Eye, EyeOff, Merge, Pencil, Plus, Trash2 } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { changePayee, deletePayee, type Payee } from "../../api/client";
import { payeesQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { DeleteDialog } from "../../components/DeleteDialog";
import { useDialogs } from "../../components/dialogs";
import { CheckField, SearchField } from "../../components/fields";
import { Menu } from "../../components/Menu";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_MENU, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { MergeDialog, PayeeDialog } from "./PayeeDialogs";
import { findPayees, MOST_SHOWN } from "./search";

function PayeeMenu({ payee }: { payee: Payee }) {
  const dialogs = useDialogs();
  const change = useChange(({ id, name, version, is_active }: Payee) => changePayee(id, { name, version, is_active }));
  const setActive = (is_active: boolean, message: string) => () => {
    const onSuccess = () => {
      notify(message);
    };
    change.start({ ...payee, is_active }, { onSuccess, onError: notify });
  };
  return (
    <Menu
      label={`Actions for ${payee.name}`}
      items={[
        {
          label: "Edit ...",
          icon: Pencil,
          onSelect: () => {
            dialogs.open(<PayeeDialog payee={payee} />);
          },
        },
        {
          label: "Merge into another payee ...",
          icon: Merge,
          onSelect: () => {
            dialogs.open(<MergeDialog payee={payee} />);
          },
        },
        payee.is_active
          ? {
              label: "Deactivate",
              icon: EyeOff,
              onSelect: setActive(false, "The payee is no longer suggested. Nothing was deleted."),
            }
          : { label: "Activate", icon: Eye, onSelect: setActive(true, "The payee is active again.") },
        {
          label: "Delete ...",
          icon: Trash2,
          danger: true,
          onSelect: () => {
            dialogs.open(
              <DeleteDialog what="payee" name={payee.name} send={() => deletePayee(payee)}>
                {payee.aliases.length > 0 && <p className="mt-2">Its other names are forgotten too.</p>}
              </DeleteDialog>,
            );
          },
        },
      ]}
    />
  );
}

function PayeeRow({ payee }: { payee: Payee }) {
  return (
    <tr className={cn(BODY_ROW, !payee.is_active && "text-slate-500")}>
      <td className={CELL}>
        <bdi>{payee.name}</bdi>
        {!payee.is_active && <span className="ml-2">inactive</span>}
      </td>
      <td className={cn(CELL, "text-slate-500")}>
        {payee.aliases.map(({ id, name }, index) => (
          <span key={id}>
            {index > 0 && ", "}
            <bdi>{name}</bdi>
          </span>
        ))}
      </td>
      <td className={CELL_MENU}>
        <PayeeMenu payee={payee} />
      </td>
    </tr>
  );
}

export function PayeesPage() {
  const { data: payees } = useSuspenseQuery(payeesQuery);
  const [search, setSearch] = useState("");
  const [showInactive, setShowInactive] = useState(false);
  const dialogs = useDialogs();
  const { shown, count } = findPayees(
    payees.filter(({ is_active }) => is_active || showInactive),
    useDeferredValue(search),
  );

  return (
    <Page
      title="Payees"
      help="payees"
      actions={
        <>
          {payees.some(({ is_active }) => !is_active) && (
            <CheckField label="Show inactive payees" checked={showInactive} onChange={setShowInactive} />
          )}
          {payees.length > 0 && <SearchField label="Search payees" value={search} onChange={setSearch} />}
          <Button
            look="primary"
            onClick={() => {
              dialogs.open(<PayeeDialog />);
            }}
          >
            <Plus aria-hidden="true" />
            New payee
          </Button>
        </>
      }
    >
      {payees.length === 0 ? (
        <p className="max-w-xl text-slate-600">
          There are no payees yet. A payee is a shop, a company or a person that you pay, or that pays you. You can
          create them here. They are also created when you type a new name in the register of an account.
        </p>
      ) : (
        <>
          <table className={TABLE}>
            <thead>
              <tr>
                <th className={HEAD}>Payee</th>
                <th className={HEAD}>Other names</th>
                <th className={HEAD_MENU}>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((payee) => (
                <PayeeRow key={payee.id} payee={payee} />
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-sm text-slate-500">
            {count === 0 && "No payee was found."}
            {count > 0 && count <= MOST_SHOWN && (count === 1 ? "1 payee" : `${count} payees`)}
            {count > MOST_SHOWN && `The first ${MOST_SHOWN} of ${count} payees. Search to see others.`}
          </p>
        </>
      )}
    </Page>
  );
}
