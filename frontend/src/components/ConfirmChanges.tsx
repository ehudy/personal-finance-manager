import type { ApiProblem } from "../api/client";
import { ConfirmDialog } from "./Dialog";

const TITLES: Readonly<Record<string, string>> = { reconciled: "Change a reconciled entry?" };

/** Something has consequences for other records. They are listed, and it is only done if the user agrees. */
export function ConfirmChanges({ problem, action, isBusy = false, onConfirm, onClose }: {
  problem: ApiProblem; action: string; isBusy?: boolean; onConfirm: () => void; onClose: () => void;
}) {
  return (
    <ConfirmDialog
      title={TITLES[problem.code] ?? "Change later transactions too?"}
      action={action}
      look="danger"
      cancel="Change nothing"
      isBusy={isBusy}
      onClose={onClose}
      onConfirm={onConfirm}
    >
      <p>{problem.message}</p>
      <ul className="my-2 max-h-56 list-disc space-y-1 overflow-y-auto pl-5">
        {problem.details.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      <p>{problem.advice}</p>
    </ConfirmDialog>
  );
}
