import { useSuspenseQuery } from "@tanstack/react-query";
import { categoriesQuery } from "../../api/queries";
import { comparable } from "../../lib/sort";
import { CategoryDialog } from "../categories/CategoryDialog";

interface NewCategoryDialogProps {
  /** What was typed, for example "Snacks", or "Food: Snacks" for a subcategory. */
  name: string;
  isIncome: boolean;
  onCreated: (id: number) => void;
}

/** Creates a category that is missing while an entry is typed. */
export function NewCategoryDialog({ name, isIncome, onCreated }: NewCategoryDialogProps) {
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const [first = "", ...rest] = name.split(":");
  const parent = categories.find(
    ({ name: other, parent_id, is_active }) => parent_id === null && is_active && comparable(other) === comparable(first),
  );
  const own = rest.join(":").trim();
  return (
    <CategoryDialog
      name={parent && own !== "" ? own : name}
      kind={isIncome ? "income" : "expense"}
      {...(parent && own !== "" && { parent })}
      onCreated={onCreated}
    />
  );
}
