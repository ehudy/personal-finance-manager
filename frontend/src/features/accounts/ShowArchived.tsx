import { useSuspenseQuery } from "@tanstack/react-query";
import { changePreferences } from "../../api/client";
import { preferencesQuery, useChange } from "../../api/queries";
import { CheckField } from "../../components/fields";
import { notify } from "../../components/Notices";

/** Whether archived accounts are shown. The choice is stored, so it is the same after the next start. */
export function ShowArchived() {
  const { data } = useSuspenseQuery(preferencesQuery);
  const change = useChange((show_archived: boolean) => changePreferences({ show_archived }));
  return (
    <CheckField
      label="Show archived accounts"
      checked={change.isPending ? (change.variables ?? false) : data.show_archived}
      onChange={(checked) => {
        change.start(checked, { onError: notify });
      }}
    />
  );
}
