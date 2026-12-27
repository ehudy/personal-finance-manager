import { useSuspenseQuery } from "@tanstack/react-query";
import type { Security } from "../../api/client";
import { securitiesQuery } from "../../api/queries";
import type { InputProps } from "../../components/inputs";
import { Suggest, type Suggestions } from "../../components/Suggest";
import { quoted } from "../../lib/names";
import { byName, comparable, fit } from "../../lib/sort";

/** Securities whose name or symbol fits to the typed text, the best first. */
export function findSecurities(securities: readonly Security[], typed: string): Security[] {
  const text = comparable(typed);
  return securities
    .flatMap((one) => {
      const places = [one.name, one.symbol ?? ""].flatMap((name) => {
        const place = text === "" ? 0 : name === "" ? null : fit(comparable(name), text);
        return place === null ? [] : [place];
      });
      return places.length === 0 ? [] : [{ one, place: Math.min(...places) }];
    })
    .sort((a, b) => a.place - b.place || byName(a.one, b.one))
    .map(({ one }) => one);
}

interface SecurityInputProps extends Omit<InputProps, "onChange"> {
  /** The number of the chosen one, or an empty text if the typed name belongs to none. */
  onChoose: (text: string, id: string) => void;
  /** Opens the window for a security that does not exist yet. */
  onCreate: (name: string) => void;
  arrowsBelongToTable?: boolean;
}

/** A security, by its name or symbol. */
export function SecurityInput({ onChoose, onCreate, ...input }: SecurityInputProps) {
  const { data } = useSuspenseQuery(securitiesQuery);
  const offered = data.filter(({ is_active }) => is_active);

  function find(typed: string): Suggestions {
    const found = findSecurities(offered, typed);
    const name = typed.trim();
    const isKnown = offered.some((one) => comparable(one.name) === comparable(name));
    return {
      list: [
        ...found.map((one) => ({
          key: one.id,
          text: one.name,
          note: [one.symbol, one.currency_code].filter(Boolean).join(", "),
          choose: () => {
            onChoose(one.name, String(one.id));
          },
        })),
        ...(isKnown ? [] : [{
          key: "new", text: name === "" ? "New security ..." : `New security ${quoted(name)} ...`, isCommand: true,
          choose: () => {
            onCreate(name);
          },
        }]),
      ],
      isFirstTaken: name !== "" && found.length > 0,
    };
  }

  return (
    <Suggest
      opensWhenEmpty
      {...input}
      onChange={(text) => {
        const same = offered.find((one) => comparable(one.name) === comparable(text));
        onChoose(text, same ? String(same.id) : "");
      }}
      find={find}
    />
  );
}
