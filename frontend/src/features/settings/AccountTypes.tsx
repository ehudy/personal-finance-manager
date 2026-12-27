import { useSuspenseQuery } from "@tanstack/react-query";
import { Eye, EyeOff, Pencil, Plus, Trash2 } from "lucide-react";
import { Fragment } from "react";
import {
  type AccountType, changeAccountType, changeSubtype, deleteAccountType, deleteSubtype, type Subtype,
} from "../../api/client";
import { accountTypesQuery, useChange } from "../../api/queries";
import { DeleteDialog } from "../../components/DeleteDialog";
import { useDialogs } from "../../components/dialogs";
import { Menu, type MenuItem } from "../../components/Menu";
import { notify } from "../../components/Notices";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_MENU, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { byName } from "../../lib/sort";
import { BEHAVIORS, CLASSES, SubtypeDialog, TypeDialog } from "./TypeDialogs";

/** Hides something from new accounts, or offers it again. Existing accounts keep it. */
function useVisibility(send: (is_active: boolean) => Promise<null>) {
  const change = useChange(send);
  return (isActive: boolean): MenuItem => ({
    label: isActive ? "Hide from new accounts" : "Offer for new accounts",
    icon: isActive ? EyeOff : Eye,
    onSelect: () => {
      change.start(!isActive, { onError: notify });
    },
  });
}

function TypeMenu({ type }: { type: AccountType }) {
  const dialogs = useDialogs();
  const visibility = useVisibility((is_active) => {
    const { name, ledger_class, behavior, version } = type;
    return changeAccountType(type.id, { name, ledger_class, behavior, version, is_active });
  });
  const items: (MenuItem | false)[] = [
    !type.is_system && {
      label: "Edit ...",
      icon: Pencil,
      onSelect: () => {
        dialogs.open(<TypeDialog type={type} />);
      },
    },
    {
      label: "Add a subtype ...",
      icon: Plus,
      onSelect: () => {
        dialogs.open(<SubtypeDialog type={type} />);
      },
    },
    visibility(type.is_active),
    !type.is_system && {
      label: "Delete ...",
      icon: Trash2,
      danger: true,
      onSelect: () => {
        dialogs.open(
          <DeleteDialog what="account type" name={type.name} send={() => deleteAccountType(type)}>
            {type.subtypes.length > 0 && <p className="mt-2">Its subtypes are deleted too.</p>}
          </DeleteDialog>,
        );
      },
    },
  ];
  return <Menu label={`Actions for ${type.name}`} items={items.filter((item) => item !== false)} />;
}

function SubtypeMenu({ type, subtype }: { type: AccountType; subtype: Subtype }) {
  const dialogs = useDialogs();
  const visibility = useVisibility((is_active) =>
    changeSubtype(subtype.id, { name: subtype.name, version: subtype.version, is_active }),
  );
  return (
    <Menu
      label={`Actions for ${subtype.name}`}
      items={[
        {
          label: "Edit ...",
          icon: Pencil,
          onSelect: () => {
            dialogs.open(<SubtypeDialog type={type} subtype={subtype} />);
          },
        },
        visibility(subtype.is_active),
        {
          label: "Delete ...",
          icon: Trash2,
          danger: true,
          onSelect: () => {
            dialogs.open(<DeleteDialog what="subtype" name={subtype.name} send={() => deleteSubtype(subtype)} />);
          },
        },
      ]}
    />
  );
}

export function AccountTypes() {
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  return (
    <table className={TABLE}>
      <thead>
        <tr>
          <th className={HEAD}>Type</th>
          <th className={cn(HEAD, "w-[25%]")}>What it is</th>
          <th className={cn(HEAD, "w-[25%] max-md:hidden")}>How it is kept</th>
          <th className={HEAD_MENU}>
            <span className="sr-only">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {types.map((type) => (
          <Fragment key={type.id}>
            <tr className={cn(BODY_ROW, !type.is_active && "text-slate-500")}>
              <td className={cn(CELL, "font-medium")}>
                <bdi>{type.name}</bdi>
                {!type.is_active && <span className="ml-2 font-normal">hidden from new accounts</span>}
              </td>
              <td className={CELL}>{CLASSES[type.ledger_class]}</td>
              <td className={cn(CELL, "max-md:hidden")}>{BEHAVIORS[type.behavior]}</td>
              <td className={CELL_MENU}>
                <TypeMenu type={type} />
              </td>
            </tr>
            {[...type.subtypes].sort(byName).map((subtype) => (
              <tr key={subtype.id} className={cn(BODY_ROW, !subtype.is_active && "text-slate-500")}>
                <td className={cn(CELL, "pl-8")}>
                  <bdi>{subtype.name}</bdi>
                  {!subtype.is_active && <span className="ml-2">hidden from new accounts</span>}
                </td>
                <td />
                <td className="max-md:hidden" />
                <td className={CELL_MENU}>
                  <SubtypeMenu type={type} subtype={subtype} />
                </td>
              </tr>
            ))}
          </Fragment>
        ))}
      </tbody>
    </table>
  );
}
