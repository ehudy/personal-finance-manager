import { useState } from "react";
import { ApiProblem } from "../api/client";
import { useChange } from "../api/queries";

type Values = Readonly<Record<string, string | boolean>>;
/** Explanations for single inputs, by the names that the server uses. */
export type Errors = Readonly<Record<string, string>>;

interface FormOptions<Typed extends Values, Fields, Result> {
  initial: Typed;
  /** Turns what the user typed into what the server expects, or explains what is wrong. */
  read: (values: Typed) => { fields: Fields } | { errors: Errors };
  send: (fields: Fields) => Promise<Result>;
  onSaved: (result: Result) => void;
}

/** The state of a form. The inputs have the same names as in the API, so the server can refuse a single one. */
export function useForm<Typed extends Values, Fields, Result>(options: FormOptions<Typed, Fields, Result>) {
  const [initial] = useState(options.initial);
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState<Errors>({});
  const [refusals, setRefusals] = useState(0);
  const change = useChange(options.send);

  function refuse(found: Errors) {
    setErrors(found);
    setRefusals((count) => count + 1);
  }

  function set(changes: Partial<Typed>) {
    setValues((old) => ({ ...old, ...changes }));
    setErrors((old) => Object.fromEntries(Object.entries(old).filter(([name]) => !(name in changes))));
  }

  function submit() {
    const result = options.read(values);
    if ("errors" in result) {
      refuse(result.errors);
      return;
    }
    setErrors({});
    change.start(result.fields, {
      onSuccess: options.onSaved,
      onError: (problem) => {
        if (problem instanceof ApiProblem && problem.field !== null && problem.field in values) {
          refuse({ [problem.field]: `${problem.message} ${problem.advice}`.trim() });
        }
      },
    });
  }

  const isShownByInput = change.error instanceof ApiProblem && (change.error.field ?? "") in values;
  return {
    values,
    /** How often the form was not accepted. The cursor then goes to the first mistake, but not while typing. */
    refusals,
    set,
    submit,
    isChanged: Object.keys(initial).some((name) => values[name] !== initial[name]),
    isSaving: change.isPending,
    /** A problem that belongs to the whole form. */
    problem: isShownByInput ? null : change.error,
    /** The properties of an input for text. */
    text: (name: keyof Typed & string) => ({
      value: String(values[name]),
      error: errors[name],
      onChange: (value: string) => {
        set({ [name]: value } as Partial<Typed>);
      },
    }),
  };
}

export type Form = Pick<
  ReturnType<typeof useForm>,
  "refusals" | "submit" | "isChanged" | "isSaving" | "problem"
>;
