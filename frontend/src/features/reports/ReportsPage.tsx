import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { FileSpreadsheet, FileText, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { Navigate, useParams } from "react-router";
import { downloadReport, type Report, type ReportFigure, type ReportName } from "../../api/client";
import { preferencesQuery, reportQuery, reportsQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { Estimate } from "../../components/Estimate";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { PageTabs } from "../../components/PageTabs";
import { ProblemBox } from "../../components/ProblemBox";
import { Segments } from "../../components/Segments";
import { cn } from "../../lib/cn";
import { Known, Reasons } from "../investments/Frame";
import { MissingPage } from "../../app/problems";
import { type Choices, useChoices } from "./choices";
import { Filters } from "./Filters";
import { ReferenceDialog } from "./ReferenceDialog";
import { ReportChart } from "./ReportChart";
import { percentText, ReportTable } from "./ReportTable";

/** The most important numbers, in one line. */
export function Figures({ figures, currency }: { figures: readonly ReportFigure[]; currency: string }) {
  if (figures.length === 0) return null;
  return (
    <dl className="mb-5 flex flex-wrap gap-x-10 gap-y-3 rounded-md border border-slate-200 px-4 py-2.5">
      {figures.map(({ name, kind, text, is_estimate }) => (
        <div key={name}>
          <dt className="text-sm text-slate-600">{name}</dt>
          <dd className="text-xl font-semibold tabular-nums">
            {is_estimate && <Estimate />}
            {kind === "money" ? <Known amount={text} currency={currency} /> : text === null ? <Known amount={null} /> : percentText(text) || "–"}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** Two lines that show what is usual, or what the user planned. They stand for the base currency and a month. */
function ReferenceButton() {
  const { data } = useSuspenseQuery(preferencesQuery);
  const dialogs = useDialogs();
  return (
    <Button size="small" onClick={() => { dialogs.open(<ReferenceDialog lines={data} currency={data.base_currency} />); }}>
      <SlidersHorizontal aria-hidden="true" />
      Reference lines ...
    </Button>
  );
}

function Content({ report: { currency, figures, charts, tables, missing, notes }, hasReferences }: { report: Report; hasReferences: boolean }) {
  const [view, setView] = useState("");
  const views = charts.flatMap((chart) => chart.view ?? []);
  const chosen = views.includes(view) ? view : views[0];
  const pictures = charts.filter((chart) => (chart.view ?? chosen) === chosen && chart.series.some(({ amounts }) => amounts.some((amount) => amount !== null)));
  return (
    <>
      <Reasons title="This report is not complete" reasons={missing} />
      <Figures figures={figures} currency={currency} />
      {chosen !== undefined && (
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <Segments label="What the chart shows" options={views} chosen={chosen} onChoose={setView} />
          {hasReferences && chosen === views[0] && <ReferenceButton />}
        </div>
      )}
      {pictures.length > 0 && (
        <div className={cn("mb-6 grid gap-x-10 gap-y-5", pictures.length > 1 && "xl:grid-cols-2", pictures.length > 2 && "2xl:grid-cols-3")}>
          {pictures.map((chart) => (
            <figure key={chart.title} className={cn("min-w-0", pictures.length === 1 && "max-w-5xl")}>
              {/* The button above says it already, if there are several ways to see it. */}
              <figcaption className={cn("mb-1 font-semibold", chart.view != null && "sr-only")}>{chart.title}</figcaption>
              <ReportChart chart={chart} />
            </figure>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-start gap-x-10 gap-y-6">
        {tables.map((table) => (
          <section key={table.title} className="max-w-full min-w-0">
            <h3 className="mb-1.5 text-base font-semibold">{table.title}</h3>
            {table.rows.length === 0 ? <p className="text-slate-600">There is nothing to show.</p> : <ReportTable table={table} />}
          </section>
        ))}
      </div>
      {notes.length > 0 && (
        <section className="mt-5 max-w-4xl text-sm text-slate-600">
          <h3 className="font-semibold">Good to know</h3>
          <ul className="list-disc pl-5">
            {notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

/** The report as a file, with the period and everything else that was chosen. */
export function Export({ name, wish }: { name: string; wish: Choices["wish"] }) {
  const change = useChange((format: "xlsx" | "csv") => downloadReport(name, wish, format));
  const button = (format: "xlsx" | "csv", label: string, Icon: typeof FileText) => (
    <Button
      isBusy={change.isPending}
      title={`Export this report as a file for ${format === "xlsx" ? "Excel" : "any other program"}`}
      onClick={() => {
        change.start(format, { onSuccess: () => { notify("The report was exported. You find it where your downloads are."); }, onError: notify });
      }}
    >
      <Icon aria-hidden="true" />
      {label}
    </Button>
  );
  return (
    <span className="flex gap-2">
      {button("xlsx", "Export to Excel", FileSpreadsheet)}
      {button("csv", "CSV", FileText)}
    </span>
  );
}

function OneReport({ report, choices }: { report: ReportName; choices: Choices }) {
  const { data, error, isPlaceholderData } = useQuery(reportQuery(report.name, choices.wish));
  return (
    <>
      <div role="group" aria-label="What the report shows" className="mb-4 flex flex-wrap items-center gap-2">
        <Filters report={report} choices={choices} />
      </div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">
          {report.title} <span className="ml-2 text-sm font-normal text-slate-600">{data?.period}</span>
        </h2>
        <Export name={report.name} wish={choices.wish} />
      </div>
      {error ? <ProblemBox problem={error} className="max-w-3xl" /> : data ? (
        <div className={cn(isPlaceholderData && "opacity-60")} aria-busy={isPlaceholderData}>
          <Content report={data} hasReferences={report.name === "income-expenses"} />
        </div>
      ) : <p>Calculating ...</p>}
    </>
  );
}

/** All reports have the same page. The server says what each of them consists of. */
export function ReportsPage() {
  const { name } = useParams();
  const { data: reports } = useSuspenseQuery(reportsQuery);
  const choices = useChoices();
  const report = reports.find((one) => one.name === name);
  if (name === undefined) return <Navigate to={`/reports/net-worth${choices.address}`} replace />;
  if (!report) return <MissingPage />;
  return (
    <Page
      title="Reports"
      help="reports"
      tabs={<PageTabs label="All reports" search={choices.address} pages={reports.map((one) => ({ to: `/reports/${one.name}`, name: one.title }))} />}
    >
      <OneReport key={report.name} report={report} choices={choices} />
    </Page>
  );
}
