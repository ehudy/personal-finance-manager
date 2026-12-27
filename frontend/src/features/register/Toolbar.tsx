import { Filter as FilterIcon } from "lucide-react";
import { type KeyboardEvent, type ReactNode, type Ref, useState } from "react";
import { AmountInput } from "../../components/AmountInput";
import { Button } from "../../components/Button";
import { CheckField, SearchField } from "../../components/fields";
import { DateInput } from "../../components/DateInput";
import { SELECT } from "../../components/inputs";
import { Suggest, type Suggestions } from "../../components/Suggest";
import { cn } from "../../lib/cn";
import { commandName } from "../../lib/keys";
import { comparable } from "../../lib/sort";
import type { FilterText } from "./filter";
import { suggestPayees } from "./payees";
import { suggestSides } from "./sides";
import type { Filter } from "./useFilter";

interface ToolbarProps {
  /** What stands beside the search, for example details of the account. */
  children: ReactNode;
  filter: Filter;
  searchBox: Ref<HTMLInputElement>;
  /** The names of the two directions, such as "Withdrawal" and "Deposit". */
  directions: { outgoing: string; incoming: string };
  /** The keyboard goes to the first row that was found, or back to where it was. */
  onFound: () => void;
  onLeave: () => void;
}

export function Toolbar({ children, filter, searchBox, directions, onFound, onLeave }: ToolbarProps) {
  function handleKey(event: KeyboardEvent) {
    if (event.defaultPrevented || event.nativeEvent.isComposing) return;
    if (event.key === "Enter" && event.target instanceof HTMLInputElement) onFound();
    else if (event.key === "Escape") onLeave();
    else return;
    event.preventDefault();
  }

  return (
    <div onKeyDown={handleKey}>
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <div className="min-w-0 flex-1 text-sm text-slate-500">{children}</div>
        <SearchField
          ref={searchBox}
          label={`Search (${commandName("F")})`}
          className="h-7 text-sm"
          value={filter.search}
          onChange={filter.setSearch}
          onKeyDown={(event) => {
            if (event.key === "Escape") filter.setSearch("");
            if (event.key !== "ArrowDown") return;
            event.preventDefault();
            onFound();
          }}
        />
        <Button size="small" aria-expanded={filter.isOpen} onClick={filter.toggle}>
          <FilterIcon aria-hidden="true" />
          Filter
        </Button>
      </div>
      {filter.isOpen && <FilterBar filter={filter} directions={directions} />}
    </div>
  );
}

const LABEL = "flex items-center gap-1.5";

/** Everything that is typed here must be true for an entry. */
function FilterBar({ filter, directions }: Pick<ToolbarProps, "filter" | "directions">) {
  const { fields, mistakes, known, sides, setField } = filter;
  const [focused, setFocused] = useState<string | null>(null);
  // While the user is still typing a name or a date, it is no mistake yet.
  const problem = Object.entries(mistakes).find(([field]) => field !== focused);
  const input = (field: keyof FilterText, label: string, className: string) => ({
    "data-field": field,
    "aria-label": label,
    "aria-invalid": field !== focused && field in mistakes,
    className: cn("h-7", className),
    value: fields[field],
    onChange: (text: string) => {
      setField({ [field]: text });
    },
  });
  const findPayees = (typed: string): Suggestions => ({
    list: suggestPayees(known, typed, true).map(({ payee, alias }) => ({
      key: payee.id,
      text: payee.name,
      note: alias,
      choose: () => {
        setField({ payee: payee.name });
      },
    })),
    isFirstTaken: comparable(typed) !== "",
  });
  const findSides = (typed: string): Suggestions => ({
    list: suggestSides(sides, typed).map(({ text }) => ({
      key: text,
      text,
      choose: () => {
        setField({ side: text });
      },
    })),
    isFirstTaken: comparable(typed) !== "",
  });

  return (
    <div
      role="group"
      aria-label="Filter"
      className="mb-1.5 flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm"
      onFocus={(event) => {
        setFocused(event.target.dataset.field ?? null);
      }}
      onBlur={() => {
        setFocused(null);
      }}
    >
      <span className={LABEL}>
        Date <DateInput {...input("from", "From date", "w-28")} autoFocus /> to
        <DateInput {...input("to", "To date", "w-28")} />
      </span>
      <span className={LABEL}>
        Payee <Suggest {...input("payee", "Payee", "w-40")} find={findPayees} />
      </span>
      <span className={LABEL}>
        Category or account <Suggest {...input("side", "Category or account", "w-44")} find={findSides} />
      </span>
      <span className={LABEL}>
        Amount <AmountInput {...input("lowest", "Smallest amount", "w-24")} calculator="none" /> to
        <AmountInput {...input("highest", "Largest amount", "w-24")} calculator="none" />
      </span>
      <select
        aria-label="Direction"
        className={cn(SELECT, "h-7 w-auto")}
        value={fields.direction}
        onChange={(event) => {
          setField({ direction: event.target.value as FilterText["direction"] });
        }}
      >
        <option value="">All amounts</option>
        <option value="outgoing">Only {directions.outgoing.toLowerCase()}s</option>
        <option value="incoming">Only {directions.incoming.toLowerCase()}s</option>
      </select>
      <select
        aria-label="Status"
        className={cn(SELECT, "h-7 w-auto")}
        value={fields.status}
        onChange={(event) => {
          setField({ status: event.target.value as FilterText["status"] });
        }}
      >
        <option value="">Any status</option>
        <option value="none">Not cleared</option>
        <option value="cleared">Cleared</option>
        <option value="reconciled">Reconciled</option>
      </select>
      <CheckField
        label="Only without an exchange rate"
        checked={fields.rate !== ""}
        onChange={(checked) => {
          setField({ rate: checked ? "missing" : "" });
        }}
      />
      {problem && (
        <p role="alert" className="text-red-700">
          {problem[1]}
        </p>
      )}
    </div>
  );
}
