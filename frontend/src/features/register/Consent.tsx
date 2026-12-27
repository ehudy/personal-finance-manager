import { useCallback } from "react";
import { ApiProblem } from "../../api/client";
import { ConfirmChanges } from "../../components/ConfirmChanges";
import { useClose, useDialogs } from "../../components/dialogs";

function ConsentDialog({ problem, onAnswer }: { problem: ApiProblem; onAnswer: (isAgreed: boolean) => void }) {
  const close = useClose();
  const answer = (isAgreed: boolean) => () => {
    close();
    onAnswer(isAgreed);
  };
  return <ConfirmChanges problem={problem} action="Save anyway" onClose={answer(false)} onConfirm={answer(true)} />;
}

/**
 * Sends a change. If the server refuses it until the user agrees, for example because the entry is reconciled, the
 * user is asked, and it is sent again. Without the agreement, it stays refused.
 */
export function useConsent() {
  const dialogs = useDialogs();
  return useCallback(
    async <Result,>(send: (confirmed: string | null) => Promise<Result>): Promise<Result> => {
      let confirmed: string | null = null;
      for (;;) {
        try {
          return await send(confirmed);
        } catch (problem) {
          if (!(problem instanceof ApiProblem) || problem.confirmation === null) throw problem;
          const isAgreed = await new Promise<boolean>((resolve) => {
            dialogs.open(<ConsentDialog problem={problem} onAnswer={resolve} />);
          });
          if (!isAgreed) throw problem;
          confirmed = problem.confirmation;
        }
      }
    },
    [dialogs],
  );
}
