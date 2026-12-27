import { type ReactNode, useId } from "react";
import { cn } from "../lib/cn";
import { AmountInput, type AmountOptions } from "./AmountInput";
import { DateInput } from "./DateInput";
import { INPUT, type InputProps, OneLine, SELECT } from "./inputs";

interface FieldProps {
  label: string;
  hint?: ReactNode;
  error?: string | undefined;
}

interface TextProps extends FieldProps {
  value: string;
  onChange: (value: string) => void;
}
/** The keyboard begins here when a window opens. Otherwise, it begins in the first field. */
type Start = Pick<InputProps, "autoFocus">;

interface Attributes {
  id: string;
  "aria-invalid": boolean;
  "aria-describedby"?: string;
}

/** The label, and below the input a hint or what is wrong. Both are connected to the input for screen readers. */
export function Field({
  label, hint, error, children,
}: FieldProps & { children: (attributes: Attributes) => ReactNode }) {
  const id = useId();
  const explanation = error ?? hint;
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-sm font-medium text-slate-600">
        {label}
      </label>
      {children({
        id,
        "aria-invalid": error !== undefined,
        ...(explanation && { "aria-describedby": `${id}-explanation` }),
      })}
      {explanation && (
        <p id={`${id}-explanation`} className={cn("mt-0.5 text-sm", error ? "text-red-700" : "text-slate-500")}>
          {explanation}
        </p>
      )}
    </div>
  );
}

export function TextField({
  value, onChange, onKeyDown, autoFocus, ...field
}: TextProps & Start & Pick<InputProps, "onKeyDown">) {
  return (
    <Field {...field}>
      {(attributes) => (
        <OneLine {...attributes} dir="auto" autoFocus={autoFocus} value={value} onChange={onChange} onKeyDown={onKeyDown} />
      )}
    </Field>
  );
}

export function LongTextField({ value, onChange, ...field }: TextProps) {
  return (
    <Field {...field}>
      {(attributes) => (
        <textarea
          {...attributes}
          dir="auto"
          rows={3}
          className={cn(INPUT, "block py-1")}
          value={value}
          onChange={(event) => {
            onChange(event.target.value);
          }}
        />
      )}
    </Field>
  );
}

export interface Option {
  value: string;
  label: string;
}

export function SelectField({
  value, onChange, options, disabled = false, ...field
}: TextProps & { options: readonly Option[]; disabled?: boolean }) {
  return (
    <Field {...field}>
      {(attributes) => (
        <select
          {...attributes}
          className={SELECT}
          disabled={disabled}
          value={value}
          onChange={(event) => {
            onChange(event.target.value);
          }}
        >
          {/* Otherwise the browser would show the first option although another one is chosen. */}
          {!options.some((option) => option.value === value) && (
            <option value={value}>{value === "" ? "" : "No longer available"}</option>
          )}
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

/** An amount as the user types it. Read it with readMoney and the same currency. */
export function AmountField({
  value, onChange, currency, isSuggested, autoFocus, placeholder, ...field
}: TextProps & Start & Pick<InputProps, "placeholder"> & Pick<AmountOptions, "isSuggested"> & { currency: string }) {
  return (
    <Field {...field}>
      {(attributes) => (
        <AmountInput
          {...attributes}
          autoFocus={autoFocus}
          placeholder={placeholder}
          value={value}
          onChange={onChange}
          currency={currency}
          isSuggested={isSuggested}
        />
      )}
    </Field>
  );
}

/** A value that follows from other fields. It looks different, and the keyboard goes past it. */
export function CalculatedField({ label, value }: { label: string; value: string }) {
  return (
    <Field label={label} hint="Calculated">
      {(attributes) => (
        <OneLine {...attributes} readOnly tabIndex={-1} className="bg-slate-100 text-right tabular-nums" value={value} onChange={() => undefined} />
      )}
    </Field>
  );
}

/** A date as the user types it. Read it with readDay. */
export function DateField({ value, onChange, autoFocus, ...field }: TextProps & Start) {
  return (
    <Field {...field}>
      {(attributes) => <DateInput {...attributes} autoFocus={autoFocus} value={value} onChange={onChange} />}
    </Field>
  );
}

export interface Choice<Value extends string> {
  value: Value;
  label: string;
  explanation: string;
}

/** A few ways to go on, each with a line that says what it does. */
export function ChoiceField<Value extends string>({ label, name, choices, value, onChange }: {
  label: string; name: string; choices: readonly Choice<Value>[]; value: Value; onChange: (value: Value) => void;
}) {
  return (
    <fieldset className="space-y-1">
      <legend className="mb-1 text-sm font-medium text-slate-600">{label}</legend>
      {choices.map((choice) => (
        <label
          key={choice.value}
          className={cn(
            "flex items-start gap-2 rounded-md border px-3 py-1.5",
            choice.value === value ? "border-accent bg-accent/5" : "border-slate-200 hover:bg-slate-50",
          )}
        >
          <input
            type="radio"
            name={name}
            className="mt-0.5 size-4 shrink-0 accent-accent"
            aria-describedby={`${name}-${choice.value}`}
            aria-label={choice.label}
            checked={choice.value === value}
            onChange={() => {
              onChange(choice.value);
            }}
          />
          <span>
            <span className="font-medium">{choice.label}</span>
            <span id={`${name}-${choice.value}`} className="block text-sm text-slate-600">{choice.explanation}</span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}

export function CheckField({
  label, checked, onChange,
}: { label: string; checked: boolean; onChange: (checked: boolean) => void }) {
  return (
    <label className="flex w-fit items-center gap-2">
      <input
        type="checkbox"
        className="size-4 accent-accent"
        checked={checked}
        onChange={(event) => {
          onChange(event.target.checked);
        }}
      />
      {label}
    </label>
  );
}

/** Filters a list while the user types. Its label is inside of it. */
export function SearchField({ label, className, ...input }: { label: string } & InputProps) {
  return (
    <OneLine type="search" dir="auto" aria-label={label} placeholder={label} className={cn("w-56", className)} {...input} />
  );
}
