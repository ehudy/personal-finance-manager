import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import type { RateDetails } from "../../api/client";
import { currenciesQuery, proposalQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { Field } from "../../components/fields";
import { OneLine } from "../../components/inputs";
import { formatDay } from "../../lib/dates";
import { originOf, type Pair, pairOf } from "../../lib/rates";

/** The order in which a rate between two currencies is always written. */
export function usePair(): (one: string, other: string) => Pair {
  const { data: currencies } = useSuspenseQuery(currenciesQuery);
  const order = currencies.map(({ code }) => code);
  return (one, other) => pairOf(one, other, order);
}

interface RateFieldProps {
  currency: string;
  base: string;
  /** The day whose rate is needed. Null while it is unknown. */
  day: string | null;
  /** The rate that was already used for this day. */
  recorded?: RateDetails | null;
  value: string;
  onChange: (text: string) => void;
  error?: string | undefined;
}

/**
 * The rate from which the value in the base currency is calculated. Usually it stays empty, and the stored rate of
 * the day is used. A rate that is too old for that is only used if the user agrees.
 */
export function RateField({ currency, base, day, recorded = null, value, onChange, error }: RateFieldProps) {
  const pair = usePair()(currency, base);
  const isRecorded = recorded !== null && [recorded.from_currency, recorded.to_currency].every((one) => pair.includes(one));
  const kept = isRecorded && recorded.source !== "typed" ? recorded : null; // without the typed one, another is needed
  const { data: proposal } = useQuery({
    ...proposalQuery(pair[0], pair[1], day ?? ""), enabled: day !== null && kept === null,
  });
  const found = kept ?? proposal?.rate ?? null;
  const isOld = kept === null && (found?.is_old ?? false);

  function hint(): ReactNode {
    if (value.trim() !== "") return "Typed by you, and only used here.";
    if (found === null) {
      return proposal && (
        <span className="text-amber-800">
          No rate is known for this day. You can save without one, but the value in {base} is then unknown.
        </span>
      );
    }
    if (!isOld) return originOf(found);
    return (
      <span className="text-amber-800">
        The newest rate is from {formatDay(found.date ?? "")}. It is only used if you agree.{" "}
        <Button
          size="small"
          onClick={() => {
            onChange(found.rate);
          }}
        >
          Use {found.rate}
        </Button>
      </span>
    );
  }

  return (
    <Field label={`Exchange rate, 1 ${pair[0]} in ${pair[1]}`} hint={hint()} error={error}>
      {(attributes) => (
        <OneLine
          {...attributes}
          inputMode="decimal"
          className="w-36 text-right tabular-nums"
          placeholder={found && !isOld ? found.rate : ""}
          value={value}
          onChange={onChange}
        />
      )}
    </Field>
  );
}
