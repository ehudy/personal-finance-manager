import {
  type AccountType, changeAccountType, changeSubtype, createAccountType, createSubtype, type Subtype, type TypeFields,
} from "../../api/client";
import { useClose } from "../../components/dialogs";
import { SelectField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { notify } from "../../components/Notices";
import { useForm } from "../../components/useForm";
import { quoted } from "../../lib/names";

export const CLASSES = { asset: "Something you own", liability: "Something you owe" } as const;
/** How the application keeps an account of this type, in the words of the user. */
export const BEHAVIORS = {
  standard: "Entries",
  investment: "Entries and securities",
  valued: "Value from statements",
} as const;
const EXAMPLES = { standard: "a bank account", investment: "an account at a broker", valued: "a pension fund" } as const;

/** A debt cannot contain securities. If the user chose that before, it applies again when the class is changed back. */
function behaviorOf({ ledger_class, behavior }: Pick<TypeFields, "ledger_class" | "behavior">) {
  return ledger_class === "liability" && behavior === "investment" ? "standard" : behavior;
}

/** Creates an account type, or changes the given one, which must not be a predefined one. */
export function TypeDialog({ type }: { type?: AccountType }) {
  const close = useClose();
  const isFixed = type?.in_use ?? false;
  const form = useForm({
    initial: {
      name: type?.name ?? "",
      ledger_class: type?.ledger_class ?? "asset",
      behavior: type?.behavior ?? "standard",
    },
    read: (typed) => {
      if (typed.name.trim() === "") return { errors: { name: "Enter a name." } };
      const fields: TypeFields = { ...typed, behavior: behaviorOf(typed), is_active: type?.is_active ?? true };
      return { fields };
    },
    send: async (fields: TypeFields) => {
      if (type) await changeAccountType(type.id, { ...fields, version: type.version });
      else await createAccountType(fields);
    },
    onSaved: () => {
      close();
      notify(type ? "The account type was changed." : "The account type was created.");
    },
  });
  const { values, text, set } = form;
  const behavior = behaviorOf(values);
  const behaviors = Object.entries(BEHAVIORS).filter(
    ([behavior]) => values.ledger_class === "asset" || behavior !== "investment",
  );

  return (
    <FormDialog
      title={type ? "Edit account type" : "New account type"}
      submitLabel={type ? "Save" : "Create"}
      form={form}
    >
      <TextField label="Name" {...text("name")} />
      <SelectField
        label="What it is"
        {...text("ledger_class")}
        onChange={(value) => {
          set({ ledger_class: value === "liability" ? "liability" : "asset" });
        }}
        disabled={isFixed}
        options={Object.entries(CLASSES).map(([value, label]) => ({ value, label }))}
      />
      <SelectField
        label="How it is kept"
        {...text("behavior")}
        value={behavior}
        onChange={(value) => {
          set({ behavior: value === "investment" || value === "valued" ? value : "standard" });
        }}
        disabled={isFixed}
        options={behaviors.map(([value, label]) => ({ value, label }))}
        hint={
          isFixed
            ? "This can no longer be changed, because there are accounts of this type."
            : values.ledger_class === "asset" && `Like ${EXAMPLES[behavior]}.`
        }
      />
    </FormDialog>
  );
}

/** Creates a subtype of the given type, or changes the given one. */
export function SubtypeDialog({ type, subtype }: { type: AccountType; subtype?: Subtype }) {
  const close = useClose();
  const form = useForm({
    initial: { name: subtype?.name ?? "" },
    read: ({ name }) => (name.trim() === "" ? { errors: { name: "Enter a name." } } : { fields: { name } }),
    send: async ({ name }: { name: string }) => {
      if (subtype) {
        await changeSubtype(subtype.id, { name, is_active: subtype.is_active, version: subtype.version });
      } else {
        await createSubtype(type.id, { name, is_active: true });
      }
    },
    onSaved: () => {
      close();
      notify(subtype ? "The subtype was changed." : "The subtype was created.");
    },
  });
  return (
    <FormDialog
      title={subtype ? "Edit subtype" : `New subtype of ${quoted(type.name)}`}
      submitLabel={subtype ? "Save" : "Create"}
      form={form}
    >
      <TextField label="Name" {...form.text("name")} />
    </FormDialog>
  );
}
