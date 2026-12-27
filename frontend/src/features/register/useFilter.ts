import { useSuspenseQuery } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { accountsQuery, categoriesQuery, payeesQuery } from "../../api/queries";
import { type FilterText, NO_FILTER, readFilter } from "./filter";
import { prepare } from "./payees";
import { allSides } from "./sides";
import type { Conditions } from "./view";

/** A moment after the last letter, so that not every one of them starts a new search. */
const PAUSE = 250;

interface Typed {
  search: string;
  isOpen: boolean;
  fields: FilterText;
}
const NOTHING: Typed = { search: "", isOpen: false, fields: NO_FILTER };

/**
 * The search and the filter above a list. `before` is asked first, because a half-typed entry could disappear.
 * `onChange` gets what the server has to look for, and perhaps a transaction that has to be in sight.
 */
export function useFilter(
  before: (next: () => void) => void, onChange: (conditions: Conditions, wanted?: number) => void,
) {
  const { data: payees } = useSuspenseQuery(payeesQuery);
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const known = prepare(payees);
  const sides = useMemo(() => allSides(categories, accounts), [categories, accounts]);
  const [typed, setTyped] = useState(NOTHING);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  function change(part: Partial<Typed>, pause = PAUSE, wanted?: number) {
    const next = { ...typed, ...part };
    const isSameView = next.search === typed.search && JSON.stringify(next.fields) === JSON.stringify(typed.fields);
    if (isSameView && wanted === undefined) {
      setTyped(next); // nothing disappears, so there is nothing to ask
      return;
    }
    before(() => {
      const search = next.search.trim();
      setTyped(next);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => {
        onChange({ ...(search && { search }), ...readFilter(next.fields, known, sides).conditions }, wanted);
      }, pause);
    });
  }

  return {
    ...typed,
    known,
    sides,
    mistakes: readFilter(typed.fields, known, sides).mistakes,
    setSearch: (search: string) => {
      change({ search });
    },
    setField: (part: Partial<FilterText>) => {
      change({ fields: { ...typed.fields, ...part } });
    },
    /** Opens it with these fields, because the user wants to see something certain. */
    show: (part: Partial<FilterText>) => {
      change({ search: "", isOpen: true, fields: { ...NO_FILTER, ...part } }, 0);
    },
    /** Closing it also ends it, so nothing is ever hidden without a visible reason. */
    toggle: () => {
      change({ isOpen: !typed.isOpen, fields: NO_FILTER }, 0);
    },
    /** Shows everything, and among it this transaction. */
    clear: (wanted: number) => {
      change(NOTHING, 0, wanted);
    },
  };
}

export type Filter = ReturnType<typeof useFilter>;
