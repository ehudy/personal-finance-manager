import { Tooltip } from "./Tooltip";

const USUAL = "Estimated: a price or a stated value is missing or old. It is named on this page.";

/** Stands before an amount that does not come from a present price or statement. */
export function Estimate({ why = USUAL }: { why?: string }) {
  return (
    <Tooltip text={why}>
      <abbr aria-label={why} className="mr-1 rounded bg-amber-100 px-1 text-xs font-normal text-amber-900 no-underline">est.</abbr>
    </Tooltip>
  );
}
