import { Navigate, type RouteObject } from "react-router";
import { AccountPage } from "../features/accounts/AccountPage";
import { AccountsPage } from "../features/accounts/AccountsPage";
import { BudgetsPage } from "../features/budgets/BudgetsPage";
import { ComparePage } from "../features/budgets/ComparePage";
import { BackupPage } from "../features/backup/BackupPage";
import { CategoriesPage } from "../features/categories/CategoriesPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { HelpPage } from "../features/help/HelpPage";
import { ImportPage } from "../features/imports/ImportPage";
import { ImportsPage } from "../features/imports/ImportsPage";
import { NewImportPage } from "../features/imports/NewImportPage";
import { HoldingsPage } from "../features/investments/HoldingsPage";
import { PerformancePage } from "../features/investments/PerformancePage";
import { SecuritiesPage } from "../features/investments/SecuritiesPage";
import { PayeesPage } from "../features/payees/PayeesPage";
import { QuickenPage } from "../features/quicken/QuickenPage";
import { QuickenReportPage } from "../features/quicken/QuickenReportPage";
import { AccountStatementsPage } from "../features/reconciliation/AccountStatementsPage";
import { ReconciliationPage } from "../features/reconciliation/ReconciliationPage";
import { StatementPage } from "../features/reconciliation/StatementPage";
import { RecurringPage } from "../features/recurring/RecurringPage";
import { RecycleBinPage } from "../features/register/RecycleBinPage";
import { TransactionsPage } from "../features/register/TransactionsPage";
import { ReportsPage } from "../features/reports/ReportsPage";
import { SettingsPage } from "../features/settings/SettingsPage";
import { MissingPage, PageProblem, RoutedFullPageProblem } from "./problems";
import { Shell } from "./Shell";

/** Addresses contain only numbers, never names, because browsers keep a history of them. */
export const routes: RouteObject[] = [
  {
    element: <Shell />,
    errorElement: <RoutedFullPageProblem />,
    children: [
      {
        errorElement: <PageProblem />,
        children: [
          { index: true, element: <Navigate to="/dashboard" replace /> },
          { path: "dashboard", element: <DashboardPage /> },
          { path: "accounts", element: <AccountsPage /> },
          { path: "accounts/:id", element: <AccountPage /> },
          { path: "transactions", element: <TransactionsPage /> },
          { path: "investments", element: <HoldingsPage /> },
          { path: "investments/performance", element: <PerformancePage /> },
          { path: "investments/securities", element: <SecuritiesPage /> },
          { path: "reconciliation", element: <ReconciliationPage /> },
          { path: "reconciliation/:accountId", element: <AccountStatementsPage /> },
          { path: "reconciliation/:accountId/:id", element: <StatementPage /> },
          { path: "recurring", element: <RecurringPage /> },
          { path: "budgets", element: <BudgetsPage /> },
          { path: "budgets/compare", element: <ComparePage /> },
          { path: "reports", element: <ReportsPage /> },
          { path: "reports/:name", element: <ReportsPage /> },
          { path: "categories", element: <CategoriesPage /> },
          { path: "payees", element: <PayeesPage /> },
          { path: "import", element: <ImportsPage /> },
          { path: "import/new", element: <NewImportPage /> },
          { path: "import/:id", element: <ImportPage /> },
          { path: "import/quicken", element: <QuickenPage /> },
          { path: "import/quicken/:id", element: <QuickenReportPage /> },
          { path: "backup", element: <BackupPage /> },
          { path: "recycle-bin", element: <RecycleBinPage /> },
          { path: "settings", element: <SettingsPage /> },
          { path: "help/:topic?", element: <HelpPage /> },
          { path: "*", element: <MissingPage /> },
        ],
      },
    ],
  },
];
