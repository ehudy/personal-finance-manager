import { useSuspenseQuery } from "@tanstack/react-query";
import { CircleDollarSign, Eye, EyeOff, History, Pencil, Plus, Trash2 } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { changeSecurity, deleteSecurity, type Portfolio, savePrices, type Security } from "../../api/client";
import { portfolioQuery, pricesQuery, securitiesQuery, useChange } from "../../api/queries";
import { Button, IconButton } from "../../components/Button";
import { DeleteDialog } from "../../components/DeleteDialog";
import { Dialog, DialogBody, DialogButtons } from "../../components/Dialog";
import { useClose, useDialogs } from "../../components/dialogs";
import { CheckField, SearchField } from "../../components/fields";
import { Menu } from "../../components/Menu";
import { notify } from "../../components/Notices";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_MENU, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay, today } from "../../lib/dates";
import { formatNumber } from "../../lib/money";
import { Frame, useBrokers } from "./Frame";
import { PricesDialog } from "./PricesDialog";
import { KINDS, SecurityDialog, unitOf } from "./SecurityDialog";
import { findSecurities } from "./SecurityInput";

const SOURCES: Readonly<Record<string, string>> = { manual: "Typed", trade: "From a purchase or sale", import: "Imported" };

/** All prices of a security. A typed one can be removed, and one of a purchase belongs to the purchase. */
function PriceHistory({ security }: { security: Security }) {
  const close = useClose();
  const { data: prices } = useSuspenseQuery(pricesQuery(security.id));
  const remove = useChange((date: string) => savePrices({ date, prices: [{ security_id: security.id, price: null }] }));
  return (
    <Dialog title="Prices" onClose={close} className="w-120">
      <DialogBody>
        <p className="mb-2">
          <bdi className="font-medium">{security.name}</bdi> <span className="text-slate-600">{unitOf(security)}</span>
        </p>
        {prices.length === 0 ? (
          <p className="text-slate-600">There are no prices yet.</p>
        ) : (
          <div className="max-h-96 overflow-y-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-white">
                <tr className="border-b border-slate-200 text-left text-slate-600">
                  <th className="py-1 font-medium">Date</th>
                  <th className="py-1 text-right font-medium">Price</th>
                  <th className="py-1 pl-6 font-medium">Source</th>
                  <th className="w-10"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {prices.map(({ date, price, source }) => (
                  <tr key={date} className="h-8 border-b border-slate-100">
                    <td className="tabular-nums">{formatDay(date)}</td>
                    <td className={NUMBER}>{formatNumber(price)}</td>
                    <td className="pl-6 text-slate-600">{SOURCES[source]}</td>
                    <td>
                      {source !== "trade" && (
                        <IconButton
                          label={`Remove the price of ${formatDay(date)}`}
                          onClick={() => {
                            remove.start(date, { onError: notify });
                          }}
                        >
                          <Trash2 />
                        </IconButton>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DialogBody>
      <DialogButtons>
        {/* Not the first button above: Esc would only close its tooltip, and not the window. */}
        <Button autoFocus onClick={close}>Close</Button>
      </DialogButtons>
    </Dialog>
  );
}

function SecurityMenu({ security }: { security: Security }) {
  const dialogs = useDialogs();
  const change = useChange((is_active: boolean) => changeSecurity(security.id, { ...fieldsOf(security), is_active, version: security.version }));
  return (
    <Menu
      label={`Actions for ${security.name}`}
      items={[
        { label: "Edit ...", icon: Pencil, onSelect: () => { dialogs.open(<SecurityDialog security={security} />); } },
        { label: "Enter a price ...", icon: CircleDollarSign, onSelect: () => { dialogs.open(<PricesDialog day={today()} only={security} />); } },
        { label: "All prices ...", icon: History, onSelect: () => { dialogs.open(<PriceHistory security={security} />); } },
        {
          label: security.is_active ? "Deactivate" : "Activate",
          icon: security.is_active ? EyeOff : Eye,
          onSelect: () => {
            const onSuccess = () => {
              notify(security.is_active ? "The security is no longer suggested. Nothing was deleted." : "The security is active again.");
            };
            change.start(!security.is_active, { onSuccess, onError: notify });
          },
        },
        {
          label: "Delete ...", icon: Trash2, danger: true,
          onSelect: () => {
            dialogs.open(
              <DeleteDialog what="security" name={security.name} send={() => deleteSecurity(security)}>
                <p className="mt-2">Its prices are deleted too.</p>
              </DeleteDialog>,
            );
          },
        },
      ]}
    />
  );
}

const fieldsOf = ({ name, symbol, exchange, currency_code, security_type, is_in_hundredths, whole_shares_only, notes, is_active }: Security) =>
  ({ name, symbol, exchange, currency_code, security_type, is_in_hundredths, whole_shares_only, notes, is_active });

/** How many are held now in all accounts, and at which price. */
function heldOf({ holdings }: Portfolio, id: number) {
  const own = holdings.filter(({ security_id }) => security_id === id);
  return { accounts: own.length, price: own[0]?.price ?? null, day: own[0]?.price_date ?? null };
}

export function SecuritiesPage() {
  const brokers = useBrokers();
  const { data: securities } = useSuspenseQuery(securitiesQuery);
  const { data: portfolio } = useSuspenseQuery(portfolioQuery(today(), null));
  const dialogs = useDialogs();
  const [search, setSearch] = useState("");
  const [showInactive, setShowInactive] = useState(false);
  const shown = findSecurities(securities.filter(({ is_active }) => is_active || showInactive), useDeferredValue(search));
  return (
    <Frame
      title="Securities"
      brokers={brokers}
      isForOneAccount={false}
      actions={
        <>
          {securities.some(({ is_active }) => !is_active) && (
            <CheckField label="Show inactive ones" checked={showInactive} onChange={setShowInactive} />
          )}
          {securities.length > 0 && (
            <>
              <SearchField label="Search securities" value={search} onChange={setSearch} />
              <Button onClick={() => { dialogs.open(<PricesDialog day={today()} />); }}>
                <CircleDollarSign aria-hidden="true" />
                Prices
              </Button>
            </>
          )}
          <Button onClick={() => { dialogs.open(<SecurityDialog />); }}>
            <Plus aria-hidden="true" />
            New security
          </Button>
        </>
      }
    >
      {securities.length === 0 ? (
        <p className="max-w-xl text-slate-600">
          There are no securities yet. A security is a share, a fund or a bond. You can create it here, or while you
          enter its first purchase.
        </p>
      ) : (
        <table className={TABLE}>
          <thead>
            <tr>
              <th className={HEAD}>Security</th>
              <th className={cn(HEAD, "w-[14%]")}>Symbol</th>
              <th className={cn(HEAD, "w-[12%] max-md:hidden")}>Kind</th>
              <th className={cn(HEAD, "w-[15%]")}>Prices in</th>
              <th className={cn(HEAD, "w-[18%] text-right")}>Newest price, if held</th>
              <th className={HEAD_MENU}><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {shown.map((security) => {
              const { price, day } = heldOf(portfolio, security.id);
              return (
                <tr key={security.id} className={cn(BODY_ROW, !security.is_active && "text-slate-500")}>
                  <td className={CELL}>
                    <bdi>{security.name}</bdi>
                    {!security.is_active && <span className="ml-2">inactive</span>}
                  </td>
                  <td className={CELL}><bdi>{security.symbol}</bdi></td>
                  <td className={cn(CELL, "max-md:hidden")}>{KINDS[security.security_type]}</td>
                  <td className={CELL}>{unitOf(security)}</td>
                  <td className={cn(CELL, NUMBER)}>
                    {price !== null && day !== null && (
                      <>
                        {formatNumber(price)} <span className="text-slate-600">of {formatDay(day)}</span>
                      </>
                    )}
                  </td>
                  <td className={CELL_MENU}><SecurityMenu security={security} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {securities.length > 0 && shown.length === 0 && <p className="mt-2 text-sm text-slate-500">No security was found.</p>}
    </Frame>
  );
}
