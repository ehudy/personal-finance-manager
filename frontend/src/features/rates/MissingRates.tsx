import { useSuspenseQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { fillMissingRates, type MissingRates as Missing } from "../../api/client";
import { missingRatesQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { notify } from "../../components/Notices";
import { formatDay } from "../../lib/dates";
import { DownloadDialog } from "./RateDialogs";

const entries = (count: number) => (count === 1 ? "1 entry" : `${count} entries`);

/** For which currencies and days there is no rate. */
export function MissingList({ missing }: { missing: readonly Missing[] }) {
  return (
    <ul className="list-disc pl-5">
      {missing.map(({ currency, count, date_from, date_to }) => (
        <li key={currency}>
          {currency}: {entries(count)}{" "}
          {date_from === date_to ? `on ${formatDay(date_from)}` : `from ${formatDay(date_from)} to ${formatDay(date_to)}`}
        </li>
      ))}
    </ul>
  );
}

/** Rates of an earlier day are used for a few days, so the days before are asked for as well. */
function weekBefore(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() - 7);
  return date.toISOString().slice(0, 10);
}

/** Entries whose value in the base currency is unknown. Shown only if there are any. */
export function MissingRates({ base }: { base: string }) {
  const { data: { count, missing } } = useSuspenseQuery(missingRatesQuery);
  const navigate = useNavigate();
  const dialogs = useDialogs();
  const fill = useChange(fillMissingRates);
  if (count === 0) return null;
  const solvable = count - missing.reduce((sum, one) => sum + one.count, 0);
  const [from, to] = [missing.map((one) => one.date_from).sort()[0], missing.map((one) => one.date_to).sort().at(-1)];

  return (
    <div className="mb-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2">
      <p className="font-medium">
        {count === 1 ? "1 entry has" : `${count} entries have`} no exchange rate. The value in {base} is unknown.
      </p>
      {missing.length > 0 && (
        <>
          <p className="mt-1">No rate is stored for:</p>
          <MissingList missing={missing} />
        </>
      )}
      {solvable > 0 && <p className="mt-1">For {entries(solvable)}, there is a stored rate now.</p>}
      <div className="mt-2 flex flex-wrap gap-2">
        {solvable > 0 && (
          <Button
            size="small"
            look="primary"
            isBusy={fill.isPending}
            onClick={() => {
              fill.start(undefined, {
                onSuccess: () => {
                  notify(solvable === 1 ? "The entry has a rate now." : `${solvable} entries have a rate now.`);
                },
                onError: notify,
              });
            }}
          >
            Use the stored rates
          </Button>
        )}
        {from !== undefined && to !== undefined && (
          <Button
            size="small"
            onClick={() => {
              dialogs.open(<DownloadDialog from={weekBefore(from)} to={to} />);
            }}
          >
            Get the missing rates ...
          </Button>
        )}
        <Button size="small" onClick={() => void navigate("/transactions", { state: { rate: "missing" } })}>
          Show the entries
        </Button>
      </div>
    </div>
  );
}
