import { useSuspenseQuery } from "@tanstack/react-query";
import { ChartCandlestick, History, Pencil, TrendingUp } from "lucide-react";
import { useLocation, useNavigate, useParams } from "react-router";
import type { Account } from "../../api/client";
import { accountsQuery, accountTypesQuery } from "../../api/queries";
import { MissingPage } from "../../app/problems";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { Estimate } from "../../components/Estimate";
import { Money } from "../../components/Money";
import { Page } from "../../components/Page";
import { formatDay } from "../../lib/dates";
import { holdsSecurities } from "../investments/trade";
import { AccountDialog } from "./AccountDialog";
import { AccountMenu } from "./AccountMenu";
import { Register } from "../register/Register";
import { ValueDialog } from "./ValueDialog";
import { doubtAbout, isValuedByHand } from "./values";
import { ValuesDialog } from "./ValuesDialog";

/** What the account has today, and what it will have after the entries with a later date. */
function Balances({ account }: { account: Account }) {
  const { balance, projected_balance, projected_date, currency_code, securities_value, value } = account;
  const amount = "text-xl leading-6 font-semibold";
  if (securities_value !== null && value !== null) {
    const parts = [
      ...(account.linked_account_id === null ? [{ name: "Cash", money: balance, doubt: null }] : []),
      { name: "Securities", money: securities_value, doubt: doubtAbout(account) },
      ...(account.linked_account_id === null ? [{ name: "Value", money: value, doubt: doubtAbout(account) }] : []),
    ];
    return (
      <dl className="flex gap-5 text-right">
        {parts.map(({ name, money, doubt }) => (
          <div key={name}>
            <dt className="text-xs text-slate-600">{name}</dt>
            <dd>
              {doubt !== null && <Estimate why={doubt} />}
              <Money amount={money} currency={currency_code} className={amount} />
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  if (isValuedByHand(account) && projected_balance === null) {
    const doubt = doubtAbout(account);
    return (
      <dl className="text-right">
        <dt className="text-xs text-slate-600">
          {doubt !== null && <Estimate why={doubt} />}
          {account.valued_on === null ? "No value stated yet" : `Last stated on ${formatDay(account.valued_on)}`}
        </dt>
        <dd>
          <Money amount={balance} currency={currency_code} className={amount} />
        </dd>
      </dl>
    );
  }
  if (projected_balance === null || projected_date === null) {
    return <Money amount={balance} currency={currency_code} className={amount} />;
  }
  return (
    <dl className="flex gap-5 text-right">
      <div>
        <dt className="text-xs text-slate-600">Balance today</dt>
        <dd>
          <Money amount={balance} currency={currency_code} className={amount} />
        </dd>
      </div>
      <div className="-my-0.5 rounded-md border border-dashed border-accent bg-upcoming px-2 py-0.5">
        <dt className="text-xs text-slate-600">Projected, {formatDay(projected_date)}</dt>
        <dd>
          <Money amount={projected_balance} currency={currency_code} className={`${amount} italic`} />
        </dd>
      </div>
    </dl>
  );
}

/** What is known about the account, in one line, because the register needs the space. */
function AccountDetails({ account }: { account: Account }) {
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  const type = types.find(({ id }) => id === account.account_type_id);
  const subtype = type?.subtypes.find(({ id }) => id === account.account_subtype_id);
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const linked = accounts.find(({ id }) => id === account.linked_account_id);
  const cash = linked && `Cash in ${linked.name}`;
  const details = [type?.name, subtype?.name, account.currency_code, account.institution, account.reference, cash, account.comments];
  return (
    <ul className="flex flex-wrap gap-x-3">
      {details.filter(Boolean).map((detail, index) => (
        <li key={index} className="max-w-120 truncate" title={detail ?? ""}>
          <bdi>{detail}</bdi>
        </li>
      ))}
    </ul>
  );
}

export function AccountPage() {
  const { id } = useParams();
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  const navigate = useNavigate();
  const dialogs = useDialogs();
  // From the register of another account, the user comes to the same transfer.
  const { state } = useLocation() as { state: { transactionId?: number } | null };
  const wanted = state?.transactionId ?? null;
  const account = accounts.find((one) => String(one.id) === id);
  if (account === undefined) return <MissingPage />;
  const isInvestment = holdsSecurities(account, types);

  return (
    <Page
      title="Account"
      help={isInvestment ? "investments" : "entering-transactions"}
      fillsWindow
      heading={
        <>
          <bdi>{account.name}</bdi>
          {account.is_archived && <span className="ml-3 text-base font-normal text-slate-500">archived</span>}
        </>
      }
      actions={
        <>
          <Balances account={account} />
          {isValuedByHand(account) && (
            <>
              <Button
                look="primary"
                onClick={() => {
                  dialogs.open(<ValueDialog account={account} />);
                }}
              >
                <TrendingUp aria-hidden="true" />
                State the value
              </Button>
              <Button
                onClick={() => {
                  dialogs.open(<ValuesDialog account={account} />);
                }}
              >
                <History aria-hidden="true" />
                Values
              </Button>
            </>
          )}
          {isInvestment && (
            <Button
              onClick={() => {
                void navigate(`/investments?account=${account.id}`);
              }}
            >
              <ChartCandlestick aria-hidden="true" />
              Holdings
            </Button>
          )}
          <Button
            onClick={() => {
              dialogs.open(<AccountDialog account={account} />);
            }}
          >
            <Pencil aria-hidden="true" />
            Edit
          </Button>
          <AccountMenu
            account={account}
            onDeleted={() => {
              void navigate("/accounts", { replace: true });
            }}
          />
        </>
      }
    >
      <Register key={account.id} account={account} wanted={wanted}>
        <AccountDetails account={account} />
      </Register>
    </Page>
  );
}
