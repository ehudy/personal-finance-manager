import type { ReactElement } from "react";
import {
  Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, ReferenceArea, ReferenceLine, Tooltip, type TooltipContentProps, XAxis, YAxis,
} from "recharts";
import type { ReportChart as Chart } from "../../api/client";
import { Known } from "../investments/Frame";
import { cn } from "../../lib/cn";
import { compareNumbers, formatMoney } from "../../lib/money";

/** Always in this order, so that income is blue and expenses are orange everywhere. They are safe for color blindness. */
const COLORS = ["#257de0", "#f47230", "#00b894"];
const colorOf = (index: number) => COLORS[index] ?? "#64748b";
const GRID = "#e2e8f0";
const TEXT = { fill: "#475569", fontSize: 12 };
/** Behind the month that is not over yet, and the lines for orientation. */
const PRESENT = "#e8edf4";
const REFERENCE = "#334155";
const LONGEST = 24;

/**
 * Where an amount is drawn. Whole units are exact enough for a picture. This is the only place where an amount becomes a
 * number, and it is never shown or calculated with: what the user reads is the text from the server.
 */
const position = (amount: string | null) => (amount === null ? null : Number.parseInt(amount, 10));

/** The numbers of an axis are round, and only for orientation: 10K, 1.5M. */
const axisText = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
const onAxis = (value: number) => axisText.format(value);
/** "January 2026" becomes "Jan 26". */
const shortened = (label: string) => label.replace(/^([A-Z][a-z]{2})[a-z]* \d\d(\d\d)$/, "$1 $2");
const cut = (name: string) => (name.length > LONGEST ? `${name.slice(0, LONGEST - 1)}…` : name);

const Swatch = ({ index }: { index: number }) => (
  <span aria-hidden="true" className="inline-block size-2.5 shrink-0 rounded-xs" style={{ backgroundColor: colorOf(index) }} />
);

function Amounts({ chart, place }: { chart: Chart; place: number }) {
  return (
    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm shadow-lg">
      <p className="mb-1 font-medium"><bdi>{chart.labels[place]}</bdi></p>
      {place === chart.current && <p className="mb-1 text-slate-600">This time is not over yet.</p>}
      {chart.series.map(({ name, amounts }, index) => (
        <p key={name} className="flex items-center gap-2">
          <Swatch index={chart.is_signed && amounts[place]?.startsWith("-") ? 1 : index} />
          <span className="mr-3 text-slate-600">{name}</span>
          <span className="ml-auto font-medium">
            <Known amount={amounts[place] ?? null} currency={chart.currency} />
          </span>
        </p>
      ))}
    </div>
  );
}

/** The numbers are also in a table of the same page, so a screen reader skips the picture. */
export function ReportChart({ chart, height = 230 }: { chart: Chart; height?: number }) {
  const { kind, labels, series, currency, is_signed, references } = chart;
  const present = chart.current == null ? undefined : labels[chart.current];
  const data = labels.map((label, place) => ({
    place, label,
    ...Object.fromEntries<string | number | null>(series.flatMap(({ amounts }, index) => {
      const amount = amounts[place] ?? null;
      const at = position(amount);
      const isLess = amount?.startsWith("-") ?? false;
      return [
        [`at${index}`, at], [`text${index}`, amount === null ? "" : formatMoney(amount, currency)],
        ...(is_signed ? [["more", isLess ? null : at] as const, ["less", isLess ? at : null] as const] : []),
      ];
    })),
  }));
  const size = { width: "100%", height: kind === "bars" ? labels.length * (series.length * 16 + 12) + 34 : height };
  const hint = (
    <Tooltip
      isAnimationActive={false}
      cursor={kind === "lines" ? { stroke: "#94a3b8" } : { fill: "#f1f5f9" }}
      content={({ active, payload }: TooltipContentProps) => {
        const [first] = payload as readonly { payload?: { place: number } }[];
        const place = first?.payload?.place;
        return active && place !== undefined ? <Amounts chart={chart} place={place} /> : null;
      }}
    />
  );
  const names = is_signed ? ["Above zero", "Below zero"] : series.map(({ name }) => name);
  const hasNegative = series.some(({ amounts }) => amounts.some((amount) => amount?.startsWith("-")));
  const upright = [
    <CartesianGrid key="grid" vertical={false} stroke={GRID} />,
    <XAxis key="x" dataKey="label" tickFormatter={shortened} tick={TEXT} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={12} />,
    <YAxis key="y" width={48} tickFormatter={onAxis} tick={TEXT} tickLine={false} axisLine={false} />,
    hasNegative && <ReferenceLine key="zero" y={0} stroke="#94a3b8" />,
    present !== undefined && (kind === "lines"
      ? <ReferenceLine key="present" x={present} stroke="#94a3b8" strokeWidth={1} strokeDasharray="2 3" />
      : <ReferenceArea key="present" ifOverflow="visible" x1={present} x2={present} fill={PRESENT} fillOpacity={1} strokeOpacity={0} />),
  ];
  // Drawn after the columns, so that they are seen in front of them. Their names stand beside the chart: that of the
  // higher line above its end, and that of the other one below, so that they never cover each other.
  const highest = [...references].sort((one, other) => compareNumbers(other.amount, one.amount))[0];
  const across = references.map((one, index) => (
    <ReferenceLine
      key={one.name} y={position(one.amount) ?? 0} stroke={REFERENCE} strokeWidth={1.25} strokeDasharray={index === 0 ? "7 4" : "2 3"} ifOverflow="extendDomain"
      label={({ viewBox: { x, y, width } }: { viewBox: { x: number; y: number; width: number } }) => {
        const [left, top] = [x + width + 6, one === highest ? y - 17 : y + 13];
        return (
          <text fill={REFERENCE} fontSize={12}>
            <tspan x={left} y={top}>{one.name}</tspan>
            <tspan x={left} y={top + 14} fontWeight={600}>{formatMoney(one.amount, currency)}</tspan>
          </text>
        );
      }}
    />
  ));
  let picture: ReactElement;
  if (kind === "lines") {
    picture = (
      <LineChart data={data} responsive style={size} margin={{ top: 8, right: 12, bottom: 0, left: 0 }} accessibilityLayer={false}>
        {upright}
        {hint}
        {series.map(({ name }, index) => (
          <Line
            key={name} name={name} dataKey={`at${index}`} stroke={colorOf(index)} strokeWidth={2} isAnimationActive={false}
            dot={labels.length === 1} activeDot={{ r: 5, stroke: "#fff", strokeWidth: 2 }}
          />
        ))}
      </LineChart>
    );
  } else if (kind === "columns") {
    picture = (
      <BarChart data={data} responsive style={size} margin={{ top: references.length > 0 ? 24 : 8, right: references.length > 0 ? 118 : 12, bottom: 0, left: 0 }} barGap={2} accessibilityLayer={false}>
        {upright}
        {hint}
        {is_signed ? ["more", "less"].map((key, index) => (
          <Bar key={key} name={key} dataKey={key} stackId="one" fill={colorOf(index)} maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
        )) : series.map(({ name }, index) => (
          <Bar key={name} name={name} dataKey={`at${index}`} fill={colorOf(index)} maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
        ))}
        {across}
      </BarChart>
    );
  } else {
    picture = (
      <BarChart data={data} layout="vertical" responsive style={size} margin={{ top: 0, right: 92, bottom: 0, left: 0 }} barGap={2} accessibilityLayer={false}>
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" tickFormatter={onAxis} tick={TEXT} tickLine={false} axisLine={false} />
        <YAxis type="category" dataKey="label" width={168} tickFormatter={cut} tick={TEXT} tickLine={false} axisLine={{ stroke: GRID }} interval={0} />
        {hint}
        {series.map(({ name }, index) => (
          <Bar key={name} name={name} dataKey={`at${index}`} fill={colorOf(index)} maxBarSize={16} radius={[0, 4, 4, 0]} isAnimationActive={false}>
            <LabelList dataKey={`text${index}`} position="right" fill="#334155" fontSize={12} />
          </Bar>
        ))}
      </BarChart>
    );
  }
  return (
    <>
      {(names.length > 1 || references.length > 0 || present !== undefined) && (
        <ul className="mb-1 flex flex-wrap gap-x-4 text-sm text-slate-600">
          {names.map((name, index) => (
            <li key={name} className="flex items-center gap-1.5">
              <Swatch index={index} />
              {name}
            </li>
          ))}
          {references.map(({ name, amount }, index) => (
            <li key={name} className="flex items-center gap-1.5">
              <span aria-hidden="true" className={cn("w-5 border-t-2 border-slate-700", index === 0 ? "border-dashed" : "border-dotted")} />
              {name} {formatMoney(amount, currency)}
            </li>
          ))}
          {present !== undefined && (
            <li className="flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className={kind === "lines" ? "h-3 border-l-2 border-dotted border-slate-400" : "size-3 rounded-xs border border-slate-300"}
                style={kind === "lines" ? {} : { backgroundColor: PRESENT }}
              />
              {present} is not over yet
            </li>
          )}
        </ul>
      )}
      <div aria-hidden="true">{picture}</div>
    </>
  );
}
