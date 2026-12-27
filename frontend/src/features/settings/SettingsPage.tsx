import { useSuspenseQueries } from "@tanstack/react-query";
import { Download, Plus } from "lucide-react";
import { currenciesQuery, preferencesQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { Page } from "../../components/Page";
import { Section } from "../../components/Section";
import { ShowArchived } from "../accounts/ShowArchived";
import { BaseCurrencyDialog } from "../rates/BaseCurrencyDialog";
import { DownloadDialog, RateDialog } from "../rates/RateDialogs";
import { Rates } from "../rates/Rates";
import { AccountTypes } from "./AccountTypes";
import { DangerZone } from "./DangerZone";
import { InvestmentSettings } from "./InvestmentSettings";
import { DataCheck, Installation } from "./Installation";
import { TypeDialog } from "./TypeDialogs";
import { Updates } from "./Updates";

export function SettingsPage() {
  const [preferences, currencies] = useSuspenseQueries({ queries: [preferencesQuery, currenciesQuery] });
  const dialogs = useDialogs();
  const { base_currency } = preferences.data;
  const base = currencies.data.find(({ code }) => code === base_currency);

  return (
    <Page title="Settings" help="settings-and-your-data">
      <Section title="Display">
        <ShowArchived />
        <div className="mt-2 flex items-center gap-3">
          <p>
            Base currency of all totals: {base_currency}
            {base && `, ${base.name}`}
          </p>
          <Button
            size="small"
            onClick={() => {
              dialogs.open(<BaseCurrencyDialog />);
            }}
          >
            Change ...
          </Button>
        </div>
      </Section>
      <Section
        title="Exchange rates"
        actions={
          <div className="flex gap-2">
            <Button
              onClick={() => {
                dialogs.open(<DownloadDialog />);
              }}
            >
              <Download aria-hidden="true" />
              Get rates
            </Button>
            <Button
              onClick={() => {
                dialogs.open(<RateDialog />);
              }}
            >
              <Plus aria-hidden="true" />
              New rate
            </Button>
          </div>
        }
      >
        <Rates />
      </Section>
      <Section
        title="Account types"
        actions={
          <Button
            onClick={() => {
              dialogs.open(<TypeDialog />);
            }}
          >
            <Plus aria-hidden="true" />
            New account type
          </Button>
        }
      >
        <AccountTypes />
      </Section>
      <Section title="Investments and other assets">
        <InvestmentSettings />
      </Section>
      <Section title="Your data">
        <DataCheck />
      </Section>
      <Section title="Application updates">
        <Updates />
      </Section>
      <Section title="This installation">
        <Installation />
      </Section>
      <Section title="Danger zone">
        <DangerZone />
      </Section>
    </Page>
  );
}
