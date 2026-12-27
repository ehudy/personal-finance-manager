import { cn } from "../lib/cn";
import { formatMoney, isNegative } from "../lib/money";

/** An amount as text from the server. Negative ones have a minus sign and are red. */
export function Money({ amount, currency, className }: { amount: string; currency?: string; className?: string }) {
  return (
    <span className={cn("whitespace-nowrap tabular-nums", isNegative(amount) && "text-red-700", className)}>
      {formatMoney(amount, currency)}
    </span>
  );
}
