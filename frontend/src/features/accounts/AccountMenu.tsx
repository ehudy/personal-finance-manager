import { Archive, ArchiveRestore, FileInput, ListChecks, Pencil, Star, StarOff, Trash2 } from "lucide-react";
import { useNavigate } from "react-router";
import { type Account, changeAccount, deleteAccount } from "../../api/client";
import { useChange } from "../../api/queries";
import { DeleteDialog } from "../../components/DeleteDialog";
import { useDialogs } from "../../components/dialogs";
import { Menu, type MenuItem } from "../../components/Menu";
import { notify } from "../../components/Notices";
import { formatMoney } from "../../lib/money";
import { typedRate } from "../../lib/rates";
import { AccountDialog } from "./AccountDialog";
import { isValuedByHand } from "./values";

type Flags = Partial<Pick<Account, "is_archived" | "is_favorite">>;

/** Everything that can be done with an account. */
export function AccountMenu({ account, onDeleted }: { account: Account; onDeleted?: () => void }) {
  const dialogs = useDialogs();
  const navigate = useNavigate();
  const change = useChange((flags: Flags) => {
    // Only what can be changed. The server refuses everything that it calculates by itself, such as the balance.
    const {
      name, account_type_id, account_subtype_id, currency_code, opening_date, opening_balance, institution, reference, comments,
      is_favorite, is_archived, linked_account_id, cost_method, version,
    } = account;
    return changeAccount(account.id, {
      name, account_type_id, account_subtype_id, currency_code, opening_date, opening_balance, institution, reference, comments,
      is_favorite, is_archived, linked_account_id, cost_method, version, opening_rate: typedRate(account.opening_rate), ...flags,
    });
  });
  const apply = (flags: Flags, message: string) => () => {
    const onSuccess = () => {
      notify(message);
    };
    change.start(flags, { onSuccess, onError: notify });
  };

  const favorite: MenuItem = account.is_favorite
    ? {
        label: "Remove from favorites",
        icon: StarOff,
        onSelect: apply({ is_favorite: false }, "Removed from the favorites."),
      }
    : { label: "Add to favorites", icon: Star, onSelect: apply({ is_favorite: true }, "Added to the favorites.") };
  const archive: MenuItem = account.is_archived
    ? {
        label: "Reactivate",
        icon: ArchiveRestore,
        onSelect: apply({ is_archived: false }, "The account is active again."),
      }
    : {
        label: "Archive",
        icon: Archive,
        onSelect: apply({ is_archived: true }, "The account was archived. Nothing was deleted."),
      };

  // Only what has a balance of its own that a bank can confirm.
  const statements: MenuItem[] = isValuedByHand(account) || account.linked_account_id !== null ? [] : [
    { label: "Reconcile", icon: ListChecks, onSelect: () => void navigate(`/reconciliation/${account.id}`) },
    { label: "Import a statement", icon: FileInput, onSelect: () => void navigate(`/import/new?account=${account.id}`) },
  ];

  return (
    <Menu
      label={`Actions for ${account.name}`}
      items={[
        {
          label: "Edit ...",
          icon: Pencil,
          onSelect: () => {
            dialogs.open(<AccountDialog account={account} />);
          },
        },
        ...statements,
        favorite,
        archive,
        {
          label: "Delete ...",
          icon: Trash2,
          danger: true,
          onSelect: () => {
            dialogs.open(
              <DeleteDialog
                what="account"
                name={account.name}
                send={() => deleteAccount(account)}
                {...(onDeleted && { onDeleted })}
              >
                <p className="mt-2">
                  Its opening balance of {formatMoney(account.opening_balance, account.currency_code)} is deleted too.
                </p>
              </DeleteDialog>,
            );
          },
        },
      ]}
    />
  );
}
