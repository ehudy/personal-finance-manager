import { useState } from "react";
import type { Preferences } from "../../api/client";
import { changePreferences } from "../../api/client";
import { useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { Field } from "../../components/fields";
import { OneLine } from "../../components/inputs";
import { notify } from "../../components/Notices";

type Numbers = "old_price_days" | "old_valuation_months";

/** A small whole number, which is saved with its own button. */
export function NumberSetting({ label, name, value, unit }: {
  label: string; name: Numbers; value: Preferences[Numbers]; unit: string;
}) {
  const change = useChange(changePreferences);
  const [typed, setTyped] = useState(String(value));
  const [error, setError] = useState<string>();
  return (
    <form
      className="flex items-start gap-2"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (!/^\d{1,4}$/.test(typed.trim())) {
          setError(`Type a whole number of ${unit}.`);
          return;
        }
        change.start({ [name]: Number.parseInt(typed, 10) }, {
          onSuccess: () => {
            setError(undefined);
            notify("The setting was saved.");
          },
          onError: (problem) => {
            setError(problem.message);
          },
        });
      }}
    >
      <div className="w-80">
        <Field label={label} error={error}>
          {(attributes) => (
            <OneLine {...attributes} inputMode="numeric" className="w-24 text-right" value={typed} onChange={setTyped} />
          )}
        </Field>
      </div>
      {typed !== String(value) && <Button type="submit" className="mt-6">Save</Button>}
    </form>
  );
}
