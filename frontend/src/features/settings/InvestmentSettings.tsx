import { useSuspenseQuery } from "@tanstack/react-query";
import { changePreferences, type Preferences } from "../../api/client";
import { preferencesQuery, useChange } from "../../api/queries";
import { SelectField } from "../../components/fields";
import { notify } from "../../components/Notices";
import { METHODS, USUAL } from "../investments/trade";
import { NumberSetting } from "./NumberSetting";

/** How the cost of sold shares is usually found, and when a price or a stated value is too old to be relied on. */
export function InvestmentSettings() {
  const { data: { cost_method, old_price_days, old_valuation_months } } = useSuspenseQuery(preferencesQuery);
  const change = useChange(changePreferences);
  return (
    <div className="grid max-w-2xl gap-4">
      <SelectField
        label="Cost of sold shares"
        value={cost_method}
        options={USUAL.map((method) => ({ value: method, label: METHODS[method].name }))}
        hint={`${METHODS[cost_method].note} An account can have its own method, and so can each sale. Sales that are already entered never change.`}
        onChange={(value) => {
          change.start({ cost_method: value as Preferences["cost_method"] }, { onError: notify });
        }}
      />
      <NumberSetting label="Days after which a price is old" name="old_price_days" value={old_price_days} unit="days" />
      <NumberSetting
        label="Months after which a stated value is only an estimate"
        name="old_valuation_months"
        value={old_valuation_months}
        unit="months"
      />
    </div>
  );
}
