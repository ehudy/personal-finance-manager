import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useRouteError } from "react-router";
import { ApiProblem } from "../api/client";
import { Button } from "../components/Button";
import { Page } from "../components/Page";
import { ProblemBox } from "../components/ProblemBox";

const asError = (problem: unknown) => (problem instanceof Error ? problem : new Error("Something went wrong."));

function reload() {
  location.reload();
}

/** In place of the whole application, when it cannot even be opened. */
export function FullPageProblem({ problem }: { problem: unknown }) {
  const known = problem instanceof ApiProblem ? problem : null;
  return (
    <main className="mx-auto max-w-2xl px-6 py-16">
      <div role="alert">
        <h1 className="text-xl font-semibold">{known ? known.message : "Something went wrong."}</h1>
        <p className="mt-2 text-slate-600">{known ? known.advice : "Try again. Your data is safe."}</p>
      </div>
      <Button className="mt-6" onClick={reload}>
        Try again
      </Button>
    </main>
  );
}

export function RoutedFullPageProblem() {
  return <FullPageProblem problem={useRouteError()} />;
}

/** In place of one page. The rest of the application still works. */
export function PageProblem() {
  const queryClient = useQueryClient();
  useEffect(() => {
    // Otherwise coming back to this page would show the old problem again, without asking the server.
    queryClient.removeQueries({ predicate: ({ state }) => state.status === "error" && state.data === undefined });
  }, [queryClient]);
  return (
    <Page title="This page cannot be shown">
      <ProblemBox problem={asError(useRouteError())} />
      <Button className="mt-4" onClick={reload}>
        Try again
      </Button>
    </Page>
  );
}

export function MissingPage() {
  return (
    <Page title="This page does not exist">
      <p>
        What you are looking for may have been deleted. Go to the{" "}
        <Link to="/accounts" className="text-accent underline">
          accounts
        </Link>
        .
      </p>
    </Page>
  );
}
