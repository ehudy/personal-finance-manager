import { Suspense, use, useState } from "react";
import { createBrowserRouter } from "react-router";
import { RouterProvider } from "react-router/dom";
import { FullPageProblem } from "./problems";
import { routes } from "./routes";

function Connected({ connection }: { connection: Promise<unknown> }) {
  const problem = use(connection);
  const [router] = useState(() => createBrowserRouter(routes));
  return problem === null ? <RouterProvider router={router} /> : <FullPageProblem problem={problem} />;
}

/** `connection` becomes the problem that prevents a connection, or null if there is none. */
export function App({ connection }: { connection: Promise<unknown> }) {
  return (
    <Suspense fallback={<p className="p-6">Opening ...</p>}>
      <Connected connection={connection} />
    </Suspense>
  );
}
