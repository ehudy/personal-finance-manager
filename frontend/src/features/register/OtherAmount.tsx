import { useQuery } from "@tanstack/react-query";
import { proposalQuery } from "../../api/queries";
import { AmountInput } from "../../components/AmountInput";
import { Button } from "../../components/Button";
import { formatDay } from "../../lib/dates";
import { formatMoney, isZero, readMoney } from "../../lib/money";
import { actualRate, equation } from "../../lib/rates";
import { usePair } from "../rates/RateField";

interface OtherAmountProps {
  label: string;
  isWrong: boolean;
  /** The currency of the entry, and the other one, in which this amount is. */
  own: string;
  currency: string;
  /** The same money in the currency of the entry. Null while it is unknown. */
  amount: string | null;
  day: string | null;
  value: string;
  onChange: (text: string) => void;
}

/** What an exchange brought or cost in the other currency, and the rate that follows from it. */
export function OtherAmount({ label, isWrong, own, currency, amount, day, value, onChange }: OtherAmountProps) {
  const pair = usePair()(own, currency);
  const reading = readMoney(value, currency);
  const isAsked = value.trim() === "" && amount !== null && !isZero(amount) && day !== null;
  const { data: proposal } = useQuery({
    ...proposalQuery(own, currency, day ?? "", amount), enabled: isAsked,
  });
  const rate = amount !== null && "amount" in reading
    ? actualRate(...(pair[0] === own ? [amount, reading.amount] as const : [reading.amount, amount] as const))
    : null;
  return (
    <>
      <span className="flex items-center gap-1.5">
        <AmountInput aria-label={label} aria-invalid={isWrong} currency={currency} value={value} onChange={onChange} />
        <span className="shrink-0">{currency}</span>
      </span>
      {rate !== null && <p className="mt-0.5 text-right text-sm text-slate-500">{equation(pair, rate)}</p>}
      {isAsked && proposal?.value && proposal.rate && (
        <div className="mt-1 mb-1 text-sm text-slate-500">
          <Button
            size="small"
            title="An estimate. If the bank tells you the amount, type that one."
            onClick={() => {
              onChange(formatMoney(proposal.value ?? ""));
            }}
          >
            About {formatMoney(proposal.value)}
          </Button>
          <p className="mt-0.5">with the rate of {formatDay(proposal.rate.date ?? "")}</p>
        </div>
      )}
    </>
  );
}
