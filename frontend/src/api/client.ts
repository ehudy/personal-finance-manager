import { checksumOf } from "../lib/checksum";
import { saveFile } from "../lib/save";
import type { components, paths } from "./schema";

type Schemas = components["schemas"];
export type Status = Schemas["Status"];
export type Account = Schemas["AccountDetails"];
export type AccountFields = Schemas["AccountFields"];
export type AccountType = Schemas["AccountTypeDetails"];
export type Subtype = Schemas["SubtypeDetails"];
export type TypeFields = Schemas["TypeFields"];
export type Category = Schemas["CategoryDetails"];
export type CategoryFields = Schemas["CategoryFields"];
export type Payee = Schemas["PayeeDetails"];
export type Currency = Schemas["CurrencyDetails"];
export type Preferences = Schemas["PreferenceDetails"];
export type CheckResult = Schemas["CheckResult"];
export type Release = Schemas["Release"];
export type RateDetails = Schemas["RateDetails"];
export type StoredRate = Schemas["StoredRate"];
export type MissingRates = Schemas["MissingRates"];
export type Revaluation = Schemas["Revaluation"];
export type BackupState = Schemas["BackupState"];
export type BudgetState = Schemas["BudgetState"];
export type BudgetLine = Schemas["BudgetLineDetails"];
export type BudgetPeriod = Schemas["BudgetPeriod"];
export type BudgetLineFields = Schemas["BudgetLineFields"];
export type EntryLines = Schemas["EntryLines"];
/** Which entries a number consists of. */
export type LinesWanted = Partial<Schemas["LinesWanted"]> & Pick<Schemas["LinesWanted"], "kind" | "date_to">;
export type Dashboard = Schemas["Dashboard"];
export type Report = Schemas["Report"];
export type ReportCell = Schemas["Cell"];
export type ReportColumn = Schemas["Column"];
export type ReportRow = Schemas["ReportRow"];
export type ReportTable = Schemas["ReportTable"];
export type ReportChart = Schemas["Chart"];
export type ReportFigure = Schemas["Figure"];
export type ReportName = Schemas["ReportName"];
/** What a report is about. It ignores what it does not follow. */
export type Wish = NonNullable<paths["/api/reports/{name}"]["get"]["parameters"]["query"]>;
export type RecurringState = Schemas["RecurringState"];
export type Schedule = Schemas["ScheduleDetails"];
export type Occurrence = Schemas["OccurrenceDetails"];
/** When something comes again. Dates up to `after` do not count. */
export type Rhythm = {
  start_date: string; unit: Schedule["unit"]; interval: number; end_date: string | null; times: number | null; after: string | null;
};
export type ScheduleFields = Omit<Schemas["NewSchedule"], "entered_until">;
export type QuickenPreview = Schemas["QuickenPreview"];
export type QuickenChoices = Required<Schemas["Choices"]>;
export type QuickenReport = Schemas["QuickenReport"];
export type BackupFile = Schemas["BackupFile"];
export type BackupKind = Schemas["BackupWish"]["kind"];
export type BackupPreview = Schemas["Preview"];
export type FolderContents = Schemas["FolderContents"];
export type Row = Schemas["RowDetails"];
export type Rows = Schemas["Rows"];
export type Columns = Schemas["Columns"];
export type ColumnName = Columns["order"][number];
export type EntryFields = Omit<Schemas["NewEntry"], "request_id">;
export type Remembered = Schemas["Remembered"];
export type Draft = Schemas["DraftDetails"];
export type DraftFields = Schemas["DraftFields"];
/** An entry as it is typed: the text of every field, which can be wrong or incomplete. */
export type EntryText = Schemas["DraftContent"];
export type LineText = Schemas["DraftLine"];
export type Security = Schemas["SecurityDetails"];
export type SecurityFields = Schemas["SecurityFields"];
export type Trade = Schemas["TradeDetails"];
export type TradeFields = Omit<Schemas["NewTrade"], "request_id" | "confirmed">;
export type TradePreview = Schemas["Outcome"];
export type LotDetails = Schemas["LotDetails"];
export type Portfolio = Schemas["Portfolio"];
export type Holding = Schemas["Holding"];
export type Performance = Schemas["Performance"];
export type PriceDetails = Schemas["PriceDetails"];
export type Valuation = Schemas["ValuationDetails"];
export type ValuationFields = Omit<Schemas["NewValuation"], "request_id">;
export type AccountState = Schemas["AccountState"];
export type AccountStatements = Schemas["AccountStatements"];
export type StatementDetails = Schemas["StatementDetails"];
export type Statement = Schemas["Statement"];
export type StatementFields = Schemas["StatementFields"];
export type Completion = Schemas["Completion"];
export type ChangedEntry = Schemas["ChangedEntry"];
export type FilePreview = Schemas["FilePreview"];
export type FileMapping = Schemas["Mapping"];
export type ImportSummary = Schemas["ImportSummary"];
export type ImportDetails = Schemas["ImportDetails"];
export type ImportRow = Schemas["ImportRowDetails"];
export type EntryOnStatement = Schemas["EntryOnStatement"];
type ProblemAnswer = Schemas["ProblemAnswer"];
type Saved = Schemas["Saved"];

const STORED_KEY = "pfm-session";
const STORED_NEWS = "pfm-news";

/** A problem with an explanation for the user. */
export class ApiProblem extends Error {
  readonly code: string;
  readonly advice: string;
  /** A list that belongs to the explanation, for example of everything that uses an account. */
  readonly details: readonly string[];
  /** The input that has to be corrected. */
  readonly field: string | null;
  /** The change has consequences, which are the details. Sent again with this text, it is done. */
  readonly confirmation: string | null;

  constructor({ code, title, advice, details, field, confirmation }: Partial<ProblemAnswer> & { code: string; title: string }) {
    super(title);
    this.name = "ApiProblem";
    this.code = code;
    this.advice = advice ?? "";
    this.details = details ?? [];
    this.field = field ?? null;
    this.confirmation = confirmation ?? null;
  }
}

const OLD_PAGE = {
  title: "This page is no longer connected.",
  advice: "The application was started again, or a backup was restored. Open it with its shortcut, and continue there.",
};
const FOREIGN_TAB = {
  title: "This page is not connected.",
  advice: "Open the application with its shortcut. For your protection, a copied address or another tab does not work.",
};

function isProblemAnswer(value: unknown): value is ProblemAnswer {
  return typeof value === "object" && value !== null && "code" in value && "title" in value && "advice" in value;
}

type Method = "GET" | "POST" | "PUT" | "DELETE";
/** Browsers finish requests of a closed page only if all of them together are smaller than 64 KB. */
const LARGEST_AT_CLOSE = 10_000;

/** The answer of the server, or a problem with an explanation. */
async function ask(method: Method, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  const session = sessionStorage.getItem(STORED_KEY);
  const headers = new Headers({ "X-PFM-Session": session ?? "" });
  const content = body === undefined ? "" : JSON.stringify(body);
  if (body !== undefined) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      ...(signal && { signal }),
      ...(body !== undefined && { body: content }),
      // A change still arrives if the user closes the tab right after it.
      ...(method !== "GET" && content.length < LARGEST_AT_CLOSE && { keepalive: true }),
    });
  } catch (problem) {
    if (signal?.aborted) throw problem; // nobody waits for the answer any more
    throw new ApiProblem({
      code: "not_running",
      title: "The application is not running.",
      advice: "Start it with its shortcut. Your data is safe.",
    });
  }
  if (response.ok) return response;
  const answer: unknown = await response.json().catch(() => null);
  if (!isProblemAnswer(answer)) {
    throw new ApiProblem({ code: "unknown_answer", title: "The answer was not understood." });
  }
  // Why it is not connected is known only here.
  const code = answer.code;
  throw new ApiProblem(code !== "no_session" ? answer : session === null ? { code, ...FOREIGN_TAB } : { code, ...OLD_PAGE });
}

async function request<T>(method: Method, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await ask(method, path, body, signal);
  return (await response.json().catch(() => null)) as T; // an answer without content is not JSON
}

/**
 * Exchange the key that the launcher put behind the # sign of the address. The key is removed from the
 * address at once. The session key is kept for this tab only, so that reloading the page works.
 */
export async function connect(): Promise<void> {
  const key = new URLSearchParams(location.hash.slice(1)).get("key");
  if (key === null) return;
  history.replaceState(null, "", location.pathname);
  const { session } = await request<Schemas["SessionKey"]>("POST", "/api/session", { key });
  sessionStorage.setItem(STORED_KEY, session);
}

type Versioned<Fields> = Fields & { version: number };

export const getStatus = () => request<Status>("GET", "/api/status");
export const getCurrencies = () => request<Currency[]>("GET", "/api/currencies");
export const getPreferences = () => request<Preferences>("GET", "/api/settings");
export const changePreferences = (body: Schemas["PreferenceChange"]) => request<null>("PUT", "/api/settings", body);
export const previewBaseCurrency = (currency: string) =>
  request<Revaluation>("GET", `/api/settings/base-currency/preview?${asQuery({ currency })}`);
export const changeBaseCurrency = (currency: string) =>
  request<Revaluation>("PUT", "/api/settings/base-currency", { currency });
export const checkData = () => request<CheckResult>("POST", "/api/check");
export const checkForUpdates = () => request<Schemas["UpdateCheck"]>("POST", "/api/updates/check");
/** Asking does not count as use, but telling that somebody is here does. */
export const getTimeLeft = () => request<Schemas["Remaining"]>("GET", "/api/activity");
export const stillHere = () => request<Schemas["Remaining"]>("POST", "/api/activity");
export const stopApplication = () => request<Schemas["Stopping"]>("POST", "/api/stop");

export const getBudgets = () => request<Schemas["BudgetYear"][]>("GET", "/api/budgets");
export const getBudget = (year: number) => request<BudgetState>("GET", `/api/budgets/${year}`);
export const changeBudget = (year: number, body: Schemas["BudgetChange"]) => request<null>("PUT", `/api/budgets/${year}`, body);
export const deleteBudget = (year: number, version: number) => request<null>("DELETE", `/api/budgets/${year}?version=${version}`);
export const copyBudget = (year: number, body: Schemas["Copying"]) => request<Schemas["Copied"]>("POST", `/api/budgets/${year}/copy`, body);
export const createBudgetLine = (year: number, body: BudgetLineFields) =>
  request<Schemas["Saved"]>("POST", `/api/budgets/${year}/lines`, body);
export const changeBudgetLine = (id: number, body: Schemas["BudgetLineChange"]) => request<null>("PUT", `/api/budget-lines/${id}`, body);
export const deleteBudgetLine = ({ id, version }: Pick<BudgetLine, "id" | "version">) =>
  request<null>("DELETE", `/api/budget-lines/${id}?version=${version}`);
export const getEntryLines = (wanted: LinesWanted) => request<EntryLines>("GET", `/api/entry-lines?${asQuery(wanted)}`);
export const getDashboard = () => request<Dashboard>("GET", "/api/dashboard");
export const getReports = () => request<ReportName[]>("GET", "/api/reports");
export const getReport = (name: string, wish: Wish) => request<Report>("GET", `/api/reports/${name}?${asQuery(wish)}`);
/** The same report as a file, which the browser puts into the downloads folder. */
export async function downloadReport(name: string, wish: Wish, format: "xlsx" | "csv"): Promise<void> {
  const response = await ask("GET", `/api/reports/${name}/file?${asQuery({ ...wish, format })}`);
  const content = await response.blob().catch(() => null);
  if (!content) throw new ApiProblem({ code: "download_incomplete", title: "The file did not arrive.", advice: "Export the report again." });
  saveFile(content, `${name}-${wish.date_to}.${format}`);
}
export const getRecurring = () => request<RecurringState>("GET", "/api/schedules");
export const getScheduleDates = (rhythm: Rhythm) => request<Schemas["Dates"]>("GET", `/api/schedules/dates?${asQuery(rhythm)}`);
export const createSchedule = (body: Schemas["NewSchedule"]) => request<Schemas["Saved"]>("POST", "/api/schedules", body);
export const changeSchedule = (id: number, body: Schemas["ScheduleChange"]) => request<null>("PUT", `/api/schedules/${id}`, body);
export const setScheduleStatus = (id: number, body: Schemas["NewStatus"]) => request<null>("PUT", `/api/schedules/${id}/status`, body);
export const deleteSchedule = ({ id, version }: Schedule) => request<null>("DELETE", `/api/schedules/${id}?version=${version}`);
export const getHistory = (id: number) => request<Occurrence[]>("GET", `/api/schedules/${id}/history`);
type Date = Pick<Occurrence, "schedule_id" | "due_date">;
const addressOf = ({ schedule_id, due_date }: Date) => `/api/schedules/${schedule_id}/dates/${due_date}`;
export const changeOccurrence = (one: Date, body: Schemas["OccurrenceFields"]) => request<null>("PUT", addressOf(one), body);
export const skipOccurrence = (one: Date, skipped: boolean) => request<null>("PUT", `${addressOf(one)}/skipped`, { skipped });
export const enterOccurrence = (one: Date) => request<Schemas["Saved"]>("POST", `${addressOf(one)}/entry`);
export const acknowledge = (keys: string[]) => request<null>("POST", "/api/schedules/seen", { keys });

export const getBackups = () => request<BackupState>("GET", "/api/backups");
export const makeBackup = (kind: BackupKind) => request<BackupFile>("POST", "/api/backups", { kind });
/** A complete backup for the downloads of the browser. It counts for the reminder when all of it has arrived. */
export async function downloadBackup(): Promise<void> {
  const response = await ask("POST", "/api/backups/download");
  const name = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1];
  const content = await response.blob().catch(() => null);
  const checksum = content && (await checksumOf(content));
  if (name === undefined || !content || checksum !== response.headers.get("X-PFM-Checksum")) {
    throw new ApiProblem({ code: "download_incomplete", title: "The backup did not arrive.", advice: "Download it again." });
  }
  saveFile(content, name);
  await request<null>("POST", "/api/backups/downloaded", { checksum });
}
/** A copy of a file in the backup folder. */
export async function downloadFile({ name, size_bytes }: BackupFile): Promise<void> {
  const response = await ask("GET", `/api/backups/files/${encodeURIComponent(name)}`);
  const content = await response.blob().catch(() => null);
  if (content?.size !== size_bytes) {
    throw new ApiProblem({ code: "download_incomplete", title: "The backup did not arrive.", advice: "Download it again." });
  }
  saveFile(content, name);
}
export const remindLater = () => request<null>("POST", "/api/backups/later");
/** Without a folder, it is the usual one again. */
export const changeBackupFolder = (folder: string | null) => request<null>("PUT", "/api/backups/folder", { folder });
/** Without a path, it begins at the backup folder. */
export const getFolder = (path: string | null) => request<FolderContents>("GET", `/api/folders?${asQuery({ path })}`);
export const createFolder = (body: Schemas["NewFolder"]) => request<Schemas["Place"]>("POST", "/api/folders", body);
export const checkBackup = (path: string) => request<BackupPreview>("POST", "/api/restore/check", { path });
export const cancelRestore = () => request<null>("DELETE", "/api/restore");

/**
 * Afterwards, nothing that this page has loaded is true any more, so the whole page is opened again. Every other
 * page is disconnected by the server, and this one gets a new key.
 */
export async function restoreBackup(id: string): Promise<void> {
  beginAgain(
    await request<Schemas["NewSession"]>("POST", "/api/restore", { id }),
    "The backup was restored. A safety copy of the data before was kept.",
  );
}

/** Only possible in the demo mode. Everything else is as after restoring a backup. */
export async function resetDemo(): Promise<void> {
  beginAgain(await request<Schemas["NewSession"]>("POST", "/api/demo/reset"), "The demo has its original data again.");
}

/** Delete everything, after a complete backup. The page begins again, as after restoring a backup. */
export async function resetAll(typed: string): Promise<void> {
  const answer = await request<Schemas["Reset"]>("POST", "/api/reset", { typed });
  beginAgain(answer, `All data was deleted. Everything from before is in the backup ${answer.backup}`);
}

function beginAgain({ session }: Schemas["NewSession"], news: string): void {
  sessionStorage.setItem(STORED_KEY, session);
  sessionStorage.setItem(STORED_NEWS, news);
  const list = location.pathname.replace(/\/\d+(\/.*)?$/, ""); // the record with this number may be gone, or another one
  if (list === location.pathname) location.reload();
  else location.replace(list);
}

/** What happened just before the page was opened again. It is told only once. */
export function takeNews(): string | null {
  const news = sessionStorage.getItem(STORED_NEWS);
  sessionStorage.removeItem(STORED_NEWS);
  return news;
}

export const getRates = (currency: string, limit: number) =>
  request<Schemas["StoredRates"]>("GET", `/api/rates?${asQuery({ currency: currency || null, limit })}`);
export const saveRate = (body: Schemas["RateFields"]) => request<Saved>("PUT", "/api/rates", body);
export const deleteRate = ({ id }: StoredRate) => request<null>("DELETE", `/api/rates/${id}`);
/** The newest rate for a day, and what the amount is worth with it. */
export const getProposal = (from_currency: string, to_currency: string, date: string, amount: string | null) =>
  request<Schemas["Proposal"]>("GET", `/api/rates/proposal?${asQuery({ from_currency, to_currency, date, amount })}`);
export const downloadRates = (body: Schemas["DownloadFields"]) =>
  request<Schemas["Downloaded"]>("POST", "/api/rates/download", body);
/** The entries whose value is unknown, and for which of them there is still no rate. */
export const getMissingRates = () => request<Revaluation>("GET", "/api/rates/missing");
export const fillMissingRates = () => request<Revaluation>("POST", "/api/rates/missing");

export const getAccounts = () => request<Account[]>("GET", "/api/accounts");
export const createAccount = (body: AccountFields) => request<Saved>("POST", "/api/accounts", body);
export const changeAccount = (id: number, body: Versioned<AccountFields>) =>
  request<null>("PUT", `/api/accounts/${id}`, body);
export const deleteAccount = ({ id, version }: Account) =>
  request<null>("DELETE", `/api/accounts/${id}?version=${version}`);

export const getValuations = (accountId: number) =>
  request<Schemas["Valuations"]>("GET", `/api/accounts/${accountId}/valuations`);
/** What the account would have on a day without the valuation that is being changed. */
export const getExpectedValue = (accountId: number, day: string, without: number | null) =>
  request<Schemas["Expected"]>("GET", `/api/accounts/${accountId}/valuations/expected?${asQuery({ day, without })}`);
export const createValuation = (accountId: number, body: Schemas["NewValuation"]) =>
  request<Saved>("POST", `/api/accounts/${accountId}/valuations`, body);
export const changeValuation = (id: number, body: Schemas["ValuationChange"]) =>
  request<null>("PUT", `/api/valuations/${id}`, body);

export const getAccountTypes = () => request<AccountType[]>("GET", "/api/account-types");
export const createAccountType = (body: TypeFields) => request<Saved>("POST", "/api/account-types", body);
export const changeAccountType = (id: number, body: Versioned<TypeFields>) =>
  request<null>("PUT", `/api/account-types/${id}`, body);
export const deleteAccountType = ({ id, version }: AccountType) =>
  request<null>("DELETE", `/api/account-types/${id}?version=${version}`);
export const createSubtype = (typeId: number, body: Schemas["SubtypeFields"]) =>
  request<Saved>("POST", `/api/account-types/${typeId}/subtypes`, body);
export const changeSubtype = (id: number, body: Schemas["SubtypeChange"]) =>
  request<null>("PUT", `/api/account-subtypes/${id}`, body);
export const deleteSubtype = ({ id, version }: Subtype) =>
  request<null>("DELETE", `/api/account-subtypes/${id}?version=${version}`);

export const getCategories = () => request<Category[]>("GET", "/api/categories");
export const createCategory = (body: CategoryFields) => request<Saved>("POST", "/api/categories", body);
export const changeCategory = (id: number, body: Versioned<CategoryFields>) =>
  request<null>("PUT", `/api/categories/${id}`, body);
export const deleteCategory = ({ id, version }: Category) =>
  request<null>("DELETE", `/api/categories/${id}?version=${version}`);

export const getPayees = () => request<Payee[]>("GET", "/api/payees");
export const createPayee = (body: Schemas["PayeeFields"]) => request<Saved>("POST", "/api/payees", body);
export const changePayee = (id: number, body: Schemas["PayeeChange"]) => request<null>("PUT", `/api/payees/${id}`, body);
export const deletePayee = ({ id, version }: Payee) => request<null>("DELETE", `/api/payees/${id}?version=${version}`);
export const mergePayees = (id: number, body: Schemas["MergeFields"]) =>
  request<Schemas["Merged"]>("POST", `/api/payees/${id}/merge`, body);
export const deleteAlias = (id: number) => request<null>("DELETE", `/api/payee-aliases/${id}`);

/** The rows around a transaction if it is among them, or else from a certain one on, or else the last ones. */
export interface Page {
  around: number | null;
  offset: number | null;
  limit: number;
}
/** What to show of a register or another list of entries. A part that is left out is not a condition. */
export type View = Omit<NonNullable<paths["/api/transactions"]["get"]["parameters"]["query"]>, keyof Page>;

function asQuery(values: object): string {
  const given = Object.entries(values).filter(([, value]) => value !== undefined && value !== null);
  const each = given.flatMap(([name, value]) => (Array.isArray(value) ? value.map((one) => [name, String(one)]) : [[name, String(value)]]));
  return new URLSearchParams(each).toString();
}

const readRows = (list: string) => (view: View, page: Page, signal: AbortSignal) =>
  request<Rows>("GET", `${list}?${asQuery({ ...view, ...page })}`, undefined, signal);
export const getRegister = (accountId: number) => readRows(`/api/accounts/${accountId}/register`);
export const getTransactions = readRows("/api/transactions");
export const getRecycleBin = readRows("/api/recycle-bin");

export const getColumns = (accountId: number) => request<Columns | null>("GET", `/api/accounts/${accountId}/columns`);
export const saveColumns = (accountId: number, body: Columns) =>
  request<null>("PUT", `/api/accounts/${accountId}/columns`, body);
export const resetColumns = (accountId: number) => request<null>("DELETE", `/api/accounts/${accountId}/columns`);
export const getRemembered = (accountId: number, payeeId: number) =>
  request<Remembered>("GET", `/api/accounts/${accountId}/remembered?payee_id=${payeeId}`);

export const createEntry = (body: Schemas["NewEntry"]) => request<Saved>("POST", "/api/transactions", body);
export const changeEntry = (id: number, body: Schemas["EntryChange"]) =>
  request<null>("PUT", `/api/transactions/${id}`, body);
export const moveEntry = (id: number, body: Schemas["Move"]) =>
  request<Schemas["Moved"]>("POST", `/api/transactions/${id}/move`, body);
/** `confirmed` is the confirmation of a problem, if the user agrees with what else it changes. */
export const deleteEntry = ({ transaction_id, version }: Pick<Row, "transaction_id" | "version">, confirmed: string | null = null) =>
  request<null>("DELETE", `/api/transactions/${transaction_id}?${asQuery({ version, confirmed })}`);
export const restoreEntry = ({ transaction_id, version }: Row, confirmed: string | null = null) =>
  request<null>("POST", `/api/recycle-bin/${transaction_id}/restore`, { version, confirmed });
export const eraseEntry = ({ transaction_id, version }: Row) =>
  request<null>("DELETE", `/api/recycle-bin/${transaction_id}?version=${version}`);
/** `seen` is what the list said about its content, so that nothing disappears that the user has not seen. */
export const emptyRecycleBin = (seen: string) => request<null>("DELETE", `/api/recycle-bin?seen=${seen}`);

export const getSecurities = () => request<Security[]>("GET", "/api/securities");
export const createSecurity = (body: SecurityFields) => request<Saved>("POST", "/api/securities", body);
export const changeSecurity = (id: number, body: Versioned<SecurityFields>) =>
  request<null>("PUT", `/api/securities/${id}`, body);
export const deleteSecurity = ({ id, version }: Security) =>
  request<null>("DELETE", `/api/securities/${id}?version=${version}`);
export const getPrices = (id: number) => request<PriceDetails[]>("GET", `/api/securities/${id}/prices`);
export const savePrices = (body: Schemas["PricesOfDay"]) => request<null>("PUT", "/api/security-prices", body);
export const getPortfolio = (day: string, account_id: number | null) =>
  request<Portfolio>("GET", `/api/investments/portfolio?${asQuery({ day, account_id })}`);
export const getPerformance = (date_from: string | null, date_to: string, account_id: number | null) =>
  request<Performance>("GET", `/api/investments/performance?${asQuery({ date_from, date_to, account_id })}`);
export const previewTrade = (body: Schemas["TradePreview"], signal?: AbortSignal) =>
  request<TradePreview>("POST", "/api/investments/preview", body, signal);
export const createTrade = (body: Schemas["NewTrade"]) => request<Saved>("POST", "/api/investments/transactions", body);
export const changeTrade = (id: number, body: Schemas["TradeChange"]) =>
  request<null>("PUT", `/api/investments/transactions/${id}`, body);

export const getReconciliations = () => request<AccountState[]>("GET", "/api/reconciliations");
export const getStatements = (accountId: number) =>
  request<AccountStatements>("GET", `/api/accounts/${accountId}/reconciliations`);
export const beginStatement = (accountId: number, body: StatementFields) =>
  request<Saved>("POST", `/api/accounts/${accountId}/reconciliations`, body);
export const getStatement = (id: number) => request<Statement>("GET", `/api/reconciliations/${id}`);
export const changeStatement = (id: number, body: StatementFields) =>
  request<null>("PUT", `/api/reconciliations/${id}`, body);
export const deleteStatement = (id: number) => request<null>("DELETE", `/api/reconciliations/${id}`);
/** Without numbers, all entries that can be on the statement. */
export const tickEntries = (id: number, body: Schemas["Ticks"]) =>
  request<null>("PUT", `/api/reconciliations/${id}/ticks`, body);
export const completeStatement = (id: number, body: Completion) =>
  request<null>("POST", `/api/reconciliations/${id}/complete`, body);
/** The user has looked at what has changed since the statement was completed. */
export const confirmStatement = (id: number, body: Completion) =>
  request<null>("POST", `/api/reconciliations/${id}/confirm`, body);
export const reopenStatement = (id: number) => request<null>("POST", `/api/reconciliations/${id}/reopen`);

export const previewFile = (body: Schemas["PreviewFields"], signal?: AbortSignal) =>
  request<FilePreview>("POST", "/api/statement-files/preview", body, signal);
export const importFile = (body: Schemas["ImportFields"]) => request<Saved>("POST", "/api/statement-files/import", body);
export const previewQuicken = (body: Schemas["QuickenFiles"], signal?: AbortSignal) =>
  request<QuickenPreview>("POST", "/api/quicken/preview", body, signal);
export const importQuicken = (body: Schemas["QuickenWanted"]) => request<Saved>("POST", "/api/quicken/import", body);
export const getQuickenImports = () => request<Schemas["QuickenImport"][]>("GET", "/api/quicken");
export const getQuickenImport = (id: number) => request<Schemas["FinishedQuickenImport"]>("GET", `/api/quicken/${id}`);
export const getTemplates = () => request<Schemas["ImportTemplate"][]>("GET", "/api/import-templates");
export const deleteTemplate = (id: number) => request<null>("DELETE", `/api/import-templates/${id}`);
export const getImports = () => request<ImportSummary[]>("GET", "/api/imports");
export const getImport = (id: number) => request<ImportDetails>("GET", `/api/imports/${id}`);
export const getCandidates = (id: number, rowId: number) =>
  request<EntryOnStatement[]>("GET", `/api/imports/${id}/rows/${rowId}/candidates`);
export const matchRows = (id: number, matches: Schemas["Match"][]) =>
  request<null>("POST", `/api/imports/${id}/match`, { matches });
export const unmatchRows = (id: number, row_ids: number[]) =>
  request<null>("POST", `/api/imports/${id}/unmatch`, { row_ids });
export const ignoreRows = (id: number, row_ids: number[], is_ignored: boolean) =>
  request<null>("POST", `/api/imports/${id}/ignore`, { row_ids, is_ignored });
export const createMissing = (id: number, entries: Schemas["MissingEntry"][]) =>
  request<null>("POST", `/api/imports/${id}/entries`, { entries });
export const undoImport = (id: number) => request<null>("POST", `/api/imports/${id}/undo`);

export const getDrafts = () => request<Draft[]>("GET", "/api/drafts");
export const keepDraft = (id: string, body: DraftFields) => request<null>("PUT", `/api/drafts/${id}`, body);
export const dropDraft = (id: string) => request<null>("DELETE", `/api/drafts/${id}`);
