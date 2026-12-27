import { useSuspenseQuery } from "@tanstack/react-query";
import { type Category, type CategoryFields, changeCategory, createCategory } from "../../api/client";
import { categoriesQuery } from "../../api/queries";
import { useClose } from "../../components/dialogs";
import { SelectField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { notify } from "../../components/Notices";
import { useForm } from "../../components/useForm";
import { byName } from "../../lib/sort";

interface CategoryDialogProps {
  /** The one that is changed. Without it, a new one is created. */
  category?: Category;
  /** What a new one begins with. */
  parent?: Category;
  name?: string;
  kind?: Category["kind"];
  onCreated?: (id: number) => void;
}

export function CategoryDialog({ category, parent, name = "", kind = "expense", onCreated }: CategoryDialogProps) {
  const close = useClose();
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const hasSubcategories = categories.some(({ parent_id }) => category !== undefined && parent_id === category.id);
  /** Empty if the main category has another kind, because the user has chosen a different kind since then. */
  const parentOf = (typed: { kind: Category["kind"]; parent_id: string }) => {
    const chosen = categories.find(({ id }) => String(id) === typed.parent_id);
    return chosen && chosen.kind !== typed.kind ? "" : typed.parent_id;
  };

  const form = useForm({
    initial: {
      name: category?.name ?? name,
      kind: category?.kind ?? parent?.kind ?? kind,
      parent_id: String(category?.parent_id ?? parent?.id ?? ""),
    },
    read: (typed) => {
      if (typed.name.trim() === "") return { errors: { name: "Enter a name." } };
      const parentId = parentOf(typed);
      const fields: CategoryFields = {
        name: typed.name,
        kind: typed.kind,
        parent_id: parentId === "" ? null : Number.parseInt(parentId, 10),
        is_active: category?.is_active ?? true,
      };
      return { fields };
    },
    send: async (fields: CategoryFields) => {
      if (category === undefined) return (await createCategory(fields)).id;
      await changeCategory(category.id, { ...fields, version: category.version });
      return category.id;
    },
    onSaved: (id) => {
      close();
      if (category === undefined) onCreated?.(id);
      notify(category ? "The category was changed." : "The category was created.");
    },
  });

  const { values, text, set } = form;
  // Only main categories. A subcategory cannot have subcategories, because there are exactly two levels.
  const possibleParents = categories
    .filter(({ id, kind, parent_id, is_active }) => {
      const isChosen = String(id) === values.parent_id;
      return parent_id == null && kind === values.kind && id !== category?.id && (is_active || isChosen);
    })
    .sort(byName);

  return (
    <FormDialog
      title={category ? "Edit category" : "New category"}
      submitLabel={category ? "Save" : "Create"}
      form={form}
    >
      <TextField label="Name" {...text("name")} />
      <SelectField
        label="Kind"
        {...text("kind")}
        onChange={(kind) => {
          set({ kind: kind === "income" ? "income" : "expense" });
        }}
        disabled={hasSubcategories}
        options={[
          { value: "expense", label: "Expense" },
          { value: "income", label: "Income" },
        ]}
        hint={hasSubcategories && "Fixed, because it has subcategories."}
      />
      <SelectField
        label="Belongs to"
        {...text("parent_id")}
        value={parentOf(values)}
        disabled={hasSubcategories}
        options={[
          { value: "", label: "Nothing, it is a main category" },
          ...possibleParents.map(({ id, name }) => ({ value: String(id), label: name })),
        ]}
        hint={hasSubcategories && "It has subcategories, so it cannot become one itself."}
      />
    </FormDialog>
  );
}
