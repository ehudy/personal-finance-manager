import { useSuspenseQueries } from "@tanstack/react-query";
import type { Account, AccountType } from "../../api/client";
import { accountsQuery, accountTypesQuery, currenciesQuery, preferencesQuery } from "../../api/queries";
import { byName } from "../../lib/sort";

/**
 * What an account is worth in its own currency: its balance, and for an investment account also the securities. Null if
 * an exchange rate for them is missing.
 */
export const worthOf = ({ balance, securities_value, value }: Account): string | null =>
  value === null ? null : securities_value === null ? balance : value;

export interface Group {
  type: AccountType;
  accounts: Account[];
}

/** Accounts by type, in the order of the types. Types without accounts are left out. */
export function groupAccounts(accounts: readonly Account[], types: readonly AccountType[]): Group[] {
  return types
    .map((type) => ({ type, accounts: accounts.filter(({ account_type_id }) => account_type_id === type.id).sort(byName) }))
    .filter((group) => group.accounts.length > 0);
}

/**
 * The accounts as the sidebar and the page show them. Hidden ones still count, so no total is ever wrong.
 *
 * The currencies are loaded here too, because a window that has to wait for them opens too late: what is typed
 * right after choosing it would be lost.
 */
export function useAccounts() {
  const [accounts, types, preferences] = useSuspenseQueries({
    queries: [accountsQuery, accountTypesQuery, preferencesQuery, currenciesQuery],
  });
  const { show_archived: showArchived, base_currency: base } = preferences.data;
  const visible = accounts.data.filter((account) => showArchived || !account.is_archived);
  return {
    all: accounts.data,
    visible,
    archived: accounts.data.filter((account) => account.is_archived),
    showArchived,
    groups: groupAccounts(visible, types.data),
    base,
  };
}
