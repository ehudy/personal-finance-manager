import { useSuspenseQuery } from "@tanstack/react-query";
import { changePreferences, type Preferences } from "../../api/client";
import { preferencesQuery, useChange } from "../../api/queries";
import { SelectField } from "../../components/fields";
import { notify } from "../../components/Notices";

const MINUTES = [10, 20, 30, 60] as const;
const OPTIONS = [...MINUTES.map((one) => ({ value: String(one), label: `After ${one} minutes` })), { value: "0", label: "Never" }];

/** When the application stops by itself, because nobody uses it. */
export function StopAfter() {
  const { data: { stop_after_minutes } } = useSuspenseQuery(preferencesQuery);
  const change = useChange(changePreferences);
  return (
    <div className="max-w-2xl">
      <SelectField
        label="Stop when nobody uses it"
        value={String(stop_after_minutes)}
        options={OPTIONS}
        hint={
          stop_after_minutes === 0
            ? "It runs until you stop it or shut down the computer."
            : "The keyboard and the mouse count, in every open page. One minute before, a window asks whether you are still there."
        }
        onChange={(value) => {
          const minutes = Number.parseInt(value, 10) as NonNullable<Parameters<typeof changePreferences>[0]["stop_after_minutes"]>;
          change.start({ stop_after_minutes: minutes satisfies Preferences["stop_after_minutes"] }, { onError: notify });
        }}
      />
    </div>
  );
}
