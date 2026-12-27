import { Plus, Star } from "lucide-react";
import { Link, useSearchParams } from "react-router";
import type { Account } from "../../api/client";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { SELECT } from "../../components/inputs";
import { Estimate } from "../../components/Estimate";
import { Money } from "../../components/Money";
import { Page } from "../../components/Page";
import { sortedByText, SortHead, useOrder } from "../../components/SortHead";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_AMOUNT, HEAD_MENU, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { AccountDialog } from "./AccountDialog";
import { AccountMenu } from "./AccountMenu";
import { BaseBalance, BaseTotal } from "./BaseTotal";
import { useAccounts, worthOf } from "./groups";
import { ShowArchived } from "./ShowArchived";
import { doubtAbout } from "./values";

type Column = "name" | "type" | "subtype" | "institution";

interface Line {
  account: Account;
  type: string;
  subtype: string;
}

const textOf = ({ account, ...line }: Line, column: Column) =>
  (column === "name" || column === "institution" ? account[column] : line[column]) ?? "";

/** With the securities of an investment account. */
function Worth({ account }: { account: Account }) {
  const worth = worthOf(account);
  if (worth === null) return <span className="text-amber-800">no rate</span>;
  const doubt = doubtAbout(account);
  return (
    <>
      {doubt !== null && <Estimate why={doubt} />}
      <Money amount={worth} currency={account.currency_code} />
    </>
  );
}

/** `base` is the base currency if the balances are also shown in it. */
function AccountRow({ account, type, subtype, base }: Line & { base: string | null }) {
  return (
    <tr className={cn(BODY_ROW, account.is_archived && "text-slate-500")}>
      <td className={CELL}>
        <Link to={`/accounts/${account.id}`} className="text-accent hover:underline">
          <bdi>{account.name}</bdi>
        </Link>
        {account.is_favorite && (
          <Star aria-label="Favorite" className="ml-1.5 inline size-3.5 fill-amber-400 text-amber-700" />
        )}
        {account.is_archived && <span className="ml-2 text-sm">archived</span>}
      </td>
      <td className={CELL}>
        <bdi>{type}</bdi>
      </td>
      <td className={cn(CELL, "max-md:hidden")}>
        <bdi>{subtype}</bdi>
      </td>
      <td className={cn(CELL, "max-md:hidden")}>
        <bdi>{account.institution}</bdi>
      </td>
      <td className={cn(CELL, "max-md:hidden")}>
        <bdi>{account.reference}</bdi>
      </td>
      <td className={cn(CELL, NUMBER)}>
        <Worth account={account} />
      </td>
      {base !== null && (
        <td className={cn(CELL, NUMBER)}>
          <BaseBalance account={account} base={base} />
        </td>
      )}
      <td className={CELL_MENU}>
        <AccountMenu account={account} />
      </td>
    </tr>
  );
}

export function AccountsPage() {
  const { all, archived, showArchived, groups, base } = useAccounts();
  const dialogs = useDialogs();
  const [params, setParams] = useSearchParams(); // the chosen type is still there after going back to this page
  const { order, sortBy } = useOrder<Column>();
  const chosen = groups.find(({ type }) => String(type.id) === params.get("type"));
  const lines = (chosen ? [chosen] : groups).flatMap(({ type, accounts }) =>
    accounts.map((account) => ({
      account,
      type: type.name,
      subtype: type.subtypes.find(({ id }) => id === account.account_subtype_id)?.name ?? "",
    })),
  );
  const hidden = showArchived ? [] : archived;
  const isMixed = all.some(({ currency_code }) => currency_code !== base);
  const hasLater = all.some(({ projected_balance }) => projected_balance !== null);
  const currencies = [...new Set(all.filter(({ base_balance }) => base_balance === null).map((one) => one.currency_code))];
  const total = (accounts: readonly Account[]) => (
    <>
      {isMixed && <td />}
      <td className={cn(CELL, NUMBER, "py-1")}>
        <BaseTotal accounts={accounts} base={base} />
      </td>
    </>
  );

  return (
    <Page
      title="Accounts"
      help="accounts"
      actions={
        <>
          {archived.length > 0 && <ShowArchived />}
          {groups.length > 1 && (
            <select
              aria-label="Filter by account type"
              className={cn(SELECT, "w-auto")}
              value={chosen?.type.id ?? ""}
              onChange={(event) => {
                setParams(event.target.value === "" ? {} : { type: event.target.value }, { replace: true });
              }}
            >
              <option value="">All account types</option>
              {groups.map(({ type }) => (
                <option key={type.id} value={type.id}>
                  {type.name}
                </option>
              ))}
            </select>
          )}
          <Button
            look="primary"
            onClick={() => {
              dialogs.open(<AccountDialog />);
            }}
          >
            <Plus aria-hidden="true" />
            New account
          </Button>
        </>
      }
    >
      {all.length === 0 ? (
        <p className="max-w-xl text-slate-600">
          There are no accounts yet. Create one for each bank account, credit card, cash wallet, deposit or pension fund
          that you want to follow. You need its balance on the day on which you want to begin.
        </p>
      ) : (
        <table className={TABLE}>
          <thead>
            <tr>
              <SortHead column="name" order={order} onSort={sortBy}>
                Account
              </SortHead>
              <SortHead column="type" order={order} onSort={sortBy} className="w-[17%] max-md:w-[30%]">
                Account type
              </SortHead>
              <SortHead column="subtype" order={order} onSort={sortBy} className="w-[13%] max-md:hidden">
                Subtype
              </SortHead>
              <SortHead column="institution" order={order} onSort={sortBy} className="w-[16%] max-md:hidden">
                Institution
              </SortHead>
              <th className={cn(HEAD, "w-[12%] max-md:hidden")}>Reference</th>
              <th className={HEAD_AMOUNT}>{hasLater ? "Balance today" : "Balance"}</th>
              {isMixed && <th className={HEAD_AMOUNT}>In {base}</th>}
              <th className={HEAD_MENU}>
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {sortedByText(lines, order, textOf).map((line) => (
              <AccountRow key={line.account.id} {...line} base={isMixed ? base : null} />
            ))}
          </tbody>
          <tfoot className="border-t-2 border-slate-300">
            {chosen && (
              <tr>
                <th scope="row" className="px-2 py-1 text-left align-top font-normal">
                  <bdi>{chosen.type.name}</bdi>, shown here
                </th>
                <td />
                <td colSpan={3} className="max-md:hidden" />
                {total(chosen.accounts)}
                <td />
              </tr>
            )}
            {hidden.length > 0 && (
              <tr>
                <th scope="row" className="px-2 py-1 text-left align-top font-normal text-slate-600">
                  {hidden.length === 1 ? "1 archived account, hidden" : `${hidden.length} archived accounts, hidden`}
                </th>
                <td />
                <td colSpan={3} className="max-md:hidden" />
                {total(hidden)}
                <td />
              </tr>
            )}
            <tr className="font-semibold">
              <th scope="row" className="px-2 py-1 text-left align-top">
                {chosen ? "Total of all accounts" : "Total"}
              </th>
              <td />
              <td colSpan={3} className="max-md:hidden" />
              {total(all)}
              <td />
            </tr>
          </tfoot>
        </table>
      )}
      {currencies.length > 0 && (
        <p className="mt-3 max-w-2xl text-amber-800">
          The totals are not complete, because there is no exchange rate for {currencies.join(" and ")}. You can type
          one, or get it from the internet, in the{" "}
          <Link to="/settings" className="underline">
            settings
          </Link>
          .
        </p>
      )}
    </Page>
  );
}
