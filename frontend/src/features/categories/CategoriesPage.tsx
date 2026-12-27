import { useSuspenseQuery } from "@tanstack/react-query";
import { Eye, EyeOff, Pencil, Plus, Trash2 } from "lucide-react";
import { Fragment, useState } from "react";
import { type Category, changeCategory, deleteCategory } from "../../api/client";
import { categoriesQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { DeleteDialog } from "../../components/DeleteDialog";
import { useDialogs } from "../../components/dialogs";
import { CheckField } from "../../components/fields";
import { Menu, type MenuItem } from "../../components/Menu";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_MENU, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { byName } from "../../lib/sort";
import { CategoryDialog } from "./CategoryDialog";

function CategoryMenu({ category }: { category: Category }) {
  const dialogs = useDialogs();
  const change = useChange(({ id, ...fields }: Category) => changeCategory(id, fields));
  const setActive = (is_active: boolean, message: string) => () => {
    const onSuccess = () => {
      notify(message);
    };
    change.start({ ...category, is_active }, { onSuccess, onError: notify });
  };
  const items: (MenuItem | false)[] = [
    {
      label: "Edit ...",
      icon: Pencil,
      onSelect: () => {
        dialogs.open(<CategoryDialog category={category} />);
      },
    },
    category.parent_id == null && {
      label: "Add a subcategory ...",
      icon: Plus,
      onSelect: () => {
        dialogs.open(<CategoryDialog parent={category} />);
      },
    },
    category.is_active
      ? {
          label: "Deactivate",
          icon: EyeOff,
          onSelect: setActive(false, "The category is no longer offered for new entries. Nothing was deleted."),
        }
      : { label: "Activate", icon: Eye, onSelect: setActive(true, "The category is active again.") },
    {
      label: "Delete ...",
      icon: Trash2,
      danger: true,
      onSelect: () => {
        dialogs.open(<DeleteDialog what="category" name={category.name} send={() => deleteCategory(category)} />);
      },
    },
  ];
  return <Menu label={`Actions for ${category.name}`} items={items.filter((item) => item !== false)} />;
}

function CategoryRow({ category, isInactive }: { category: Category; isInactive: boolean }) {
  return (
    <tr className={cn(BODY_ROW, isInactive && "text-slate-500")}>
      <td className={cn(CELL, category.parent_id == null ? "font-medium" : "pl-8")}>
        <bdi>{category.name}</bdi>
        {!category.is_active && <span className="ml-2 font-normal">inactive</span>}
      </td>
      <td className={CELL_MENU}>
        <CategoryMenu category={category} />
      </td>
    </tr>
  );
}

function CategoryTable({ title, categories }: { title: string; categories: readonly Category[] }) {
  const main = categories.filter(({ parent_id }) => parent_id == null);
  return (
    <table className={TABLE}>
      <thead>
        <tr>
          <th className={HEAD}>{title}</th>
          <th className={HEAD_MENU}>
            <span className="sr-only">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {main.map((category) => (
          <Fragment key={category.id}>
            <CategoryRow category={category} isInactive={!category.is_active} />
            {categories
              .filter(({ parent_id }) => parent_id === category.id)
              .map((subcategory) => (
                <CategoryRow
                  key={subcategory.id}
                  category={subcategory}
                  isInactive={!category.is_active || !subcategory.is_active}
                />
              ))}
          </Fragment>
        ))}
        {main.length === 0 && (
          <tr>
            <td colSpan={2} className={cn(CELL, "text-slate-500")}>
              None
            </td>
          </tr>
        )}
      </tbody>
    </table>
  );
}

export function CategoriesPage() {
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const [showInactive, setShowInactive] = useState(false);
  const dialogs = useDialogs();
  // The subcategories of an inactive main category are hidden with it.
  const shown = categories.filter(({ is_active }) => is_active || showInactive).sort(byName);

  return (
    <Page
      title="Categories"
      help="categories"
      actions={
        <>
          {categories.some(({ is_active }) => !is_active) && (
            <CheckField label="Show inactive categories" checked={showInactive} onChange={setShowInactive} />
          )}
          <Button
            look="primary"
            onClick={() => {
              dialogs.open(<CategoryDialog />);
            }}
          >
            <Plus aria-hidden="true" />
            New category
          </Button>
        </>
      }
    >
      {categories.length === 0 ? (
        <p className="max-w-xl text-slate-600">
          There are no categories yet. They say what money was spent on, or where it came from. A category such as Food
          can have subcategories such as Groceries and Restaurants.
        </p>
      ) : (
        <div className="grid items-start gap-6 md:grid-cols-2">
          <CategoryTable title="Expenses" categories={shown.filter(({ kind }) => kind === "expense")} />
          <CategoryTable title="Income" categories={shown.filter(({ kind }) => kind === "income")} />
        </div>
      )}
    </Page>
  );
}
