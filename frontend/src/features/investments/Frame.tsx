import { useSuspenseQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router";
import { accountsQuery, accountTypesQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { SELECT } from "../../components/inputs";
import { Money } from "../../components/Money";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { PageTabs } from "../../components/PageTabs";
import { cn } from "../../lib/cn";
import { formatDay, today } from "../../lib/dates";
import { byName } from "../../lib/sort";
import { AccountDialog } from "../accounts/AccountDialog";
import { beginTrade, holdsSecurities } from "./trade";
import { TradeDialog } from "./TradeDialog";

const PAGES = [
  { to: "/investments", name: "Holdings" },
  { to: "/investments/performance", name: "Performance" },
  { to: "/investments/securities", name: "Securities" },
];

/** An amount that can be unknown, because a price or an exchange rate is missing. */
export function Known({ amount, currency }: { amount: string | null; currency?: string }) {
  return amount === null ? <span className="text-slate-500">unknown</span> : <Money amount={amount} {...(currency !== undefined && { currency })} />;
}

/** The investment accounts, and the one that is chosen on this page, if any. */
export function useBrokers() {
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  const [params, setParams] = useSearchParams();
  const brokers = accounts.filter((account) => holdsSecurities(account, types)).sort(byName);
  const chosen = brokers.find(({ id }) => String(id) === params.get("account"));
  return {
    brokers,
    chosen,
    nameOf: (id: number) => accounts.find((account) => account.id === id)?.name ?? "",
    choose: (id: string) => {
      setParams(id === "" ? {} : { account: id }, { replace: true });
    },
  };
}

type Brokers = ReturnType<typeof useBrokers>;

/** What all pages about investments have in common: the way to the others, the choice of an account, and a new entry. */
export function Frame({ title, brokers: { brokers, chosen, choose }, isForOneAccount = true, actions, children }: {
  title: string; brokers: Brokers; actions?: ReactNode; children: ReactNode;
  /** The page can show one account only. */
  isForOneAccount?: boolean;
}) {
  const dialogs = useDialogs();
  const search = chosen ? `?account=${chosen.id}` : "";
  const open = brokers.filter(({ is_archived }) => !is_archived);
  return (
    <Page
      title={title}
      help="investments"
      heading="Investments"
      tabs={<PageTabs label="Pages about investments" pages={PAGES} search={search} />}
      actions={
        <>
          {isForOneAccount && brokers.length > 1 && (
            <select
              aria-label="Investment account"
              className={cn(SELECT, "w-auto max-w-44")}
              value={chosen?.id ?? ""}
              onChange={(event) => {
                choose(event.target.value);
              }}
            >
              <option value="">All accounts</option>
              {brokers.map(({ id, name }) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
          )}
          {actions}
          {open.length > 0 && (
            <Button
              look="primary"
              onClick={() => {
                dialogs.open(
                  <TradeDialog
                    initial={beginTrade("buy", (chosen ?? open[0])?.id ?? null, formatDay(today()))}
                    onSaved={() => {
                      notify("The transaction was saved.");
                    }}
                  />,
                );
              }}
            >
              <Plus aria-hidden="true" />
              New transaction
            </Button>
          )}
        </>
      }
    >
      {brokers.length === 0 ? (
        <div className="max-w-xl text-slate-600">
          <p>
            There is no investment account yet. Create one for each broker or bank at which you hold shares, funds or
            bonds. After that, its purchases, sales and dividends are entered in its register or here.
          </p>
          <Button
            look="primary"
            className="mt-3"
            onClick={() => {
              dialogs.open(<AccountDialog />);
            }}
          >
            <Plus aria-hidden="true" />
            New account
          </Button>
        </div>
      ) : (
        children
      )}
    </Page>
  );
}

/** Why something is unknown, or only an estimate. */
export function Reasons({ title, reasons, children }: { title: string; reasons: readonly string[]; children?: ReactNode }) {
  if (reasons.length === 0) return null;
  return (
    <div className="mb-3 max-w-3xl rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
      <p className="font-medium">{title}</p>
      <ul className="list-disc pl-5">
        {reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>
      {children}
    </div>
  );
}
