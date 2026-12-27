import type { FileMapping, FilePreview } from "../../api/client";
import { type Option, SelectField } from "../../components/fields";
import { letterFor } from "./file";

const NONE = "";
const read = (value: string) => (value === NONE ? null : Number.parseInt(value, 10));
const ENCODINGS: readonly Option[] = [
  { value: "utf-8", label: "Unicode (UTF-8)" }, { value: "utf-16", label: "Unicode (UTF-16)" },
  { value: "cp1255", label: "Hebrew (Windows)" }, { value: "cp1252", label: "Western (Windows)" },
];

/** A heading, or if there is none, the first value of the column. */
function describe({ columns, beginning, mapping }: FilePreview, column: number): string {
  const text = columns[column]?.trim() || beginning.slice(mapping.header_row).map((row) => row[column] ?? "").find((cell) => cell.trim() !== "");
  const short = text && text.length > 40 ? `${text.slice(0, 40)}...` : text;
  return short ? `${letterFor(column)}: ${short}` : letterFor(column);
}

interface ColumnsProps {
  preview: FilePreview;
  mapping: FileMapping;
  onChange: (changes: Partial<FileMapping>) => void;
  /** Another sheet has other columns, so they are recognized again. */
  onSheet: (sheet: string) => void;
}

/** What each column of the file means. It is recognized as far as possible, and the user can correct it. */
export function Columns({ preview, mapping, onChange, onSheet }: ColumnsProps) {
  const { sheets, format, beginning, columns } = preview;
  const all = columns.map((_, column) => ({ value: String(column), label: describe(preview, column) }));
  const optional = [{ value: NONE, label: "None" }, ...all];
  const column = (value: number | null) => (value === null ? NONE : String(value));
  const isSingle = mapping.amount_column !== null;
  const heads = beginning.slice(0, 40).flatMap((row, index) => {
    const cells = row.filter((cell) => cell.trim() !== "").join(", ");
    const text = cells.length > 50 ? `${cells.slice(0, 50)}...` : cells;
    return cells === "" ? [] : [{ value: String(index + 1), label: `Row ${index + 1}: ${text}` }];
  });
  return (
    <div className="grid max-w-5xl grid-cols-4 gap-3 max-md:grid-cols-2">
      {sheets.length > 1 && (
        <SelectField
          label="Sheet"
          value={mapping.sheet ?? ""}
          options={sheets.map((name) => ({ value: name, label: name }))}
          onChange={onSheet}
        />
      )}
      <SelectField
        label="Headings"
        value={String(mapping.header_row)}
        options={[{ value: "0", label: "The file has no headings" }, ...heads]}
        onChange={(value) => { onChange({ header_row: Number.parseInt(value, 10) }); }}
      />
      <SelectField
        label="Date"
        value={column(mapping.date_column)}
        options={all}
        onChange={(value) => { onChange({ date_column: Number.parseInt(value, 10) }); }}
      />
      <SelectField
        label="Dates are written as"
        value={mapping.date_format}
        options={[
          { value: "dmy", label: "Day/month/year" }, { value: "mdy", label: "Month/day/year" }, { value: "ymd", label: "Year-month-day" },
        ]}
        onChange={(value) => { onChange({ date_format: value as FileMapping["date_format"] }); }}
      />
      <SelectField
        label="Description"
        value={column(mapping.description_column)}
        options={optional}
        onChange={(value) => { onChange({ description_column: read(value) }); }}
      />
      <SelectField
        label="More description"
        value={column(mapping.more_column)}
        options={optional}
        onChange={(value) => { onChange({ more_column: read(value) }); }}
      />
      <SelectField
        label="Reference"
        value={column(mapping.reference_column)}
        options={optional}
        onChange={(value) => { onChange({ reference_column: read(value) }); }}
      />
      <SelectField
        label="Amounts are"
        value={isSingle ? "one" : "two"}
        options={[{ value: "one", label: "In one column" }, { value: "two", label: "In two columns, out and in" }]}
        onChange={(value) => {
          const { amount_column, out_column, in_column } = mapping;
          if (value === "one") onChange({ amount_column: out_column ?? in_column, out_column: null, in_column: null });
          else onChange({ amount_column: null, out_column: amount_column, in_column: null, is_reversed: false });
        }}
      />
      {isSingle ? (
        <>
          <SelectField
            label="Amount"
            value={column(mapping.amount_column)}
            options={all}
            onChange={(value) => { onChange({ amount_column: Number.parseInt(value, 10) }); }}
          />
          <SelectField
            label="Money that goes out"
            value={mapping.is_reversed ? "plain" : "minus"}
            options={[{ value: "minus", label: "Has a minus sign" }, { value: "plain", label: "Has no sign (many cards)" }]}
            onChange={(value) => { onChange({ is_reversed: value === "plain" }); }}
          />
        </>
      ) : (
        <>
          <SelectField
            label="Money out (debit)"
            value={column(mapping.out_column)}
            options={mapping.in_column === null ? all : optional}
            onChange={(value) => { onChange({ out_column: read(value) }); }}
          />
          <SelectField
            label="Money in (credit)"
            value={column(mapping.in_column)}
            options={mapping.out_column === null ? all : optional}
            onChange={(value) => { onChange({ in_column: read(value) }); }}
          />
        </>
      )}
      <SelectField
        label="Amounts are written as"
        value={mapping.decimal_mark}
        options={[{ value: "point", label: "1,234.56" }, { value: "comma", label: "1.234,56" }]}
        onChange={(value) => { onChange({ decimal_mark: value as FileMapping["decimal_mark"] }); }}
      />
      {format === "csv" && (
        <SelectField
          label="Letters"
          value={mapping.encoding ?? "utf-8"}
          options={ENCODINGS}
          onChange={(value) => { onChange({ encoding: value as FileMapping["encoding"] }); }}
        />
      )}
    </div>
  );
}
