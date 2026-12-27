import { useSuspenseQuery } from "@tanstack/react-query";
import { FileInput, Files, Trash2 } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { deleteTemplate } from "../../api/client";
import { accountsQuery, importsQuery, quickenImportsQuery, templatesQuery } from "../../api/queries";
import { Button, IconButton } from "../../components/Button";
import { DeleteDialog } from "../../components/DeleteDialog";
import { useDialogs } from "../../components/dialogs";
import { Page } from "../../components/Page";
import { Section } from "../../components/Section";
import { BODY_ROW, CELL, HEAD, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDateTime } from "../../lib/format";
import { number, summaryOf, useParts } from "./parts";

/** The files of banks that were imported, and what the application knows about their columns. */
export function ImportsPage() {
  const { data: imports } = useSuspenseQuery(importsQuery);
  const { data: fromQuicken } = useSuspenseQuery(quickenImportsQuery);
  const { data: templates } = useSuspenseQuery(templatesQuery);
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const navigate = useNavigate();
  const dialogs = useDialogs();
  const { shown, more } = useParts(imports, 50);
  return (
    <Page
      title="Import / Export"
      help="importing-a-statement"
      actions={
        <>
          <Button onClick={() => void navigate("/import/quicken")}>
            <Files aria-hidden="true" />
            Import from Quicken
          </Button>
          <Button look="primary" onClick={() => void navigate("/import/new")}>
            <FileInput aria-hidden="true" />
            Import a statement
          </Button>
        </>
      }
    >
      <Section title="Statements from files">
        <p className="mb-3 text-slate-600">
          Import a CSV or Excel file of your bank or card. You see which rows are already in the register, and which
          ones are missing. Nothing is added or matched before you confirm it.
        </p>
        {imports.length > 0 && (
          <table className={TABLE}>
            <thead>
              <tr>
                <th className={cn(HEAD, "w-40")}>Imported</th>
                <th className={cn(HEAD, "w-[22%]")}>Account</th>
                <th className={HEAD}>File</th>
                <th className={cn(HEAD, "w-[34%]")}>Rows</th>
              </tr>
            </thead>
            <tbody>
              {shown.map(({ id, account_id, file_name, created_at, is_undone, counts }) => (
                <tr key={id} className={BODY_ROW}>
                  <td className={cn(CELL, "tabular-nums")}>
                    <Link to={`/import/${id}`} className="text-accent hover:underline">
                      {formatDateTime(created_at)}
                    </Link>
                  </td>
                  <td className={CELL}>
                    <bdi>{accounts.find((account) => account.id === account_id)?.name}</bdi>
                  </td>
                  <td className={CELL}>
                    <bdi>{file_name}</bdi>
                  </td>
                  <td className={CELL}>{is_undone ? <span className="text-slate-500">Undone</span> : summaryOf(counts)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {more}
      </Section>
      <Section title="From Quicken">
        <p className="mb-3 text-slate-600">
          Take over your accounts, categories, entries and securities from Quicken 2004 and similar versions, through QIF
          files that you export there. You see everything before it is imported, and get a report that compares the
          result with Quicken.
        </p>
        {fromQuicken.length > 0 && (
          <table className={TABLE} aria-label="Imports from Quicken">
            <thead>
              <tr>
                <th className={cn(HEAD, "w-40")}>Imported</th>
                <th className={HEAD}>Files</th>
                <th className={cn(HEAD, "w-[34%]")}>Result</th>
              </tr>
            </thead>
            <tbody>
              {fromQuicken.map(({ id, created_at, files, entries, review, differences }) => (
                <tr key={id} className={BODY_ROW}>
                  <td className={cn(CELL, "tabular-nums")}>
                    <Link to={`/import/quicken/${id}`} className="text-accent hover:underline">
                      {formatDateTime(created_at)}
                    </Link>
                  </td>
                  <td className={CELL}>
                    <bdi>{files.join(", ")}</bdi>
                  </td>
                  <td className={CELL}>
                    {[
                      number(entries, "entry", "entries"),
                      differences > 0 && number(differences, "difference", "differences"),
                      review > 0 && `${review.toLocaleString("en")} to look at`,
                    ].filter(Boolean).join(", ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>
      {templates.length > 0 && (
        <Section title="Saved column settings">
          <p className="mb-2 text-slate-600">They are used by themselves for every file with the same headings.</p>
          <ul className="max-w-md divide-y divide-slate-100 border-y border-slate-200">
            {templates.map(({ id, name }) => (
              <li key={id} className="flex items-center justify-between gap-3 px-2 py-0.5">
                <bdi className="min-w-0 truncate">{name}</bdi>
                <IconButton
                  label={`Delete ${name}`}
                  onClick={() => {
                    dialogs.open(<DeleteDialog what="column setting" name={name} send={() => deleteTemplate(id)} />);
                  }}
                >
                  <Trash2 />
                </IconButton>
              </li>
            ))}
          </ul>
        </Section>
      )}
      <Section title="Export">
        <p className="text-slate-600">
          A portable backup contains all your data as text that other programs can read too. You make one under{" "}
          <Link to="/backup" className="text-accent underline">
            Backup / Restore
          </Link>
          .
        </p>
      </Section>
    </Page>
  );
}
