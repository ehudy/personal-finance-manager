import { keepPreviousData, useQuery, useSuspenseQueries } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { type Account, ApiProblem, changeTrade, createTrade, previewTrade, type TradeFields } from "../../api/client";
import { accountsQuery, accountTypesQuery, categoriesQuery, preferencesQuery, securitiesQuery } from "../../api/queries";
import { categorySides, type Sides } from "../register/sides";
import { type Action, type ChosenLots, holdsSecurities, readTrade, type TypedTrade } from "./trade";

/** Everything that a form for investment transactions needs to know. */
export function useTradeLists() {
  const [accounts, types, securities, categories, preferences] = useSuspenseQueries({
    queries: [accountsQuery, accountTypesQuery, securitiesQuery, categoriesQuery, preferencesQuery],
  });
  const lists = {
    accounts: accounts.data, types: types.data, securities: securities.data, categories: categories.data,
    preferences: preferences.data,
  };
  const income = useMemo(() => categorySides(lists.categories, "income"), [lists.categories]);
  const expense = useMemo(() => categorySides(lists.categories, "expense"), [lists.categories]);
  return {
    ...lists,
    brokers: lists.accounts.filter((account) => holdsSecurities(account, lists.types)),
    /** The categories that fit to the action. */
    sidesFor: (kind: Action): Sides => (kind === "interest" ? income : expense),
    accountOf: (id: string): Account | undefined => lists.accounts.find((one) => String(one.id) === id),
    securityOf: (id: string) => lists.securities.find((one) => String(one.id) === id),
  };
}

/**
 * What the typed transaction means, as the server calculates it. While something is missing, there is no answer. The
 * last one stays until the next one is here, so that nothing flickers.
 */
export function useTradePreview(typed: TypedTrade | null, lots: ChosenLots = {}, transactionId: number | null = null) {
  const reading = typed && readTrade(typed, lots);
  const fields = reading && "fields" in reading ? reading.fields : null;
  const { data, error, isPlaceholderData } = useQuery({
    queryKey: ["trade-preview", transactionId, fields],
    queryFn: ({ signal }) => previewTrade({ ...(fields as TradeFields), transaction_id: transactionId }, signal),
    enabled: fields !== null,
    placeholderData: keepPreviousData,
    gcTime: 0,
  });
  return {
    preview: fields === null || error ? null : (data ?? null),
    isCurrent: !isPlaceholderData,
    problem: fields !== null && error instanceof ApiProblem ? error : null,
  };
}

interface Target {
  transactionId: number;
  version: number;
}

/** Saves a transaction. If it changes later ones, the server refuses first, and lists the changes. */
export function useSaveTrade(target: Target | null, id?: string) {
  const [ownId] = useState(() => crypto.randomUUID());
  const requestId = id ?? ownId;
  return async (fields: TradeFields, confirmed: string | null): Promise<number> => {
    if (target === null) return (await createTrade({ ...fields, request_id: requestId, confirmed })).id;
    await changeTrade(target.transactionId, { ...fields, version: target.version, confirmed });
    return target.transactionId;
  };
}
