import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router";
import { SearchField } from "../../components/fields";
import { addressOf, findPlace, type Place, plain, search, type Topic, wordsOf } from "../../components/help/guide";
import { GUIDE_LINK, GuideText } from "../../components/help/GuideText";
import { Page } from "../../components/Page";
import { cn } from "../../lib/cn";
import { altName } from "../../lib/keys";
import { MissingPage } from "../../app/problems";

/** The topics in the order in which someone needs them. */
export const GROUPS: readonly { name: string; topics: readonly string[] }[] = [
  { name: "At a glance", topics: ["examples-step-by-step", "keyboard-shortcuts"] },
  { name: "First steps", topics: ["the-screen", "accounts", "account-types", "categories", "payees"] },
  {
    name: "Every day",
    topics: [
      "entering-transactions", "dates-amounts-and-keys", "finding-transactions", "recurring-transactions",
      "importing-a-statement", "importing-from-quicken", "reconciliation",
    ],
  },
  { name: "Plans and results", topics: ["dashboard", "budgets", "reports"] },
  {
    name: "Currencies and investments",
    topics: ["currencies-and-exchange-rates", "investments", "pension-funds-and-other-assets"],
  },
  { name: "The application", topics: ["settings-and-your-data", "backups", "the-demo"] },
];

/** Questions that come up again and again. */
const OFTEN: readonly string[] = [
  "keyboard-shortcuts", "reconciliation#when-a-difference-remains", "investments#a-commission-that-another-account-pays",
  "investments#calculating-one-value-from-the-others", "entering-transactions#splits", "dates-amounts-and-keys#the-calculator",
  "currencies-and-exchange-rates", "backups",
];

const showLink = (place: Place, text: ReactNode) => <Link to={addressOf(place)} className={GUIDE_LINK}>{text}</Link>;

function Topics({ now }: { now: Topic | null }) {
  const { hash } = useLocation();
  return GROUPS.map(({ name, topics }) => (
    <section key={name}>
      <h2 className="mt-3 mb-0.5 px-2 text-sm font-semibold text-slate-600">{name}</h2>
      <ul>
        {topics.flatMap((id) => findPlace(id) ?? []).map((place) => (
          <li key={place.topic.id}>
            <Link
              to={addressOf(place)}
              aria-current={place.topic === now ? "page" : undefined}
              className="block rounded-md px-2 py-0.5 hover:bg-slate-100 aria-[current=page]:bg-accent-soft aria-[current=page]:font-medium aria-[current=page]:text-accent-dark"
            >
              {place.topic.title}
            </Link>
            {place.topic === now && now.parts.length > 0 && (
              <ul className="my-0.5 ml-3 border-l border-slate-200 pl-1">
                {now.parts.map((part) => (
                  <li key={part.id}>
                    <Link
                      to={addressOf({ topic: now, part })}
                      className={cn("block rounded-md px-2 text-sm hover:bg-slate-100", hash === `#${part.id}` ? "text-accent-dark" : "text-slate-600")}
                    >
                      {part.title}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </section>
  ));
}

const LONGEST = 150;
const shortened = (text: string) => (text.length > LONGEST ? `${text.slice(0, text.lastIndexOf(" ", LONGEST))} ...` : text);

function Results({ typed }: { typed: string }) {
  const found = useMemo(() => search(typed), [typed]);
  return (
    <>
      <p aria-live="polite" className="mt-2 px-2 text-sm text-slate-600">
        {found.length === 0 ? "Nothing was found. Try fewer or other words." : `Found in ${found.length === 1 ? "one place" : `${found.length} places`}`}
      </p>
      <ul aria-label="Results">
        {found.map(({ place, sentence }) => (
          <li key={addressOf(place)}>
            <Link to={addressOf(place)} className="block rounded-md px-2 py-1 hover:bg-slate-100">
              <span className="font-medium text-accent">{(place.part ?? place.topic).title}</span>
              {place.part !== null && <span className="text-sm text-slate-500"> in {place.topic.title}</span>}
              <span className="block text-sm text-slate-600">{shortened(sentence)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

function Overview() {
  const examples = findPlace("examples-step-by-step");
  const list = (places: readonly Place[]) => (
    <ul className="list-disc space-y-1 pl-6">
      {places.map((place) => <li key={addressOf(place)}>{showLink(place, plain((place.part ?? place.topic).title))}</li>)}
    </ul>
  );
  return (
    <div className="max-w-3xl space-y-3 leading-relaxed">
      <p>
        Choose a topic, or type what you are looking for. On every page, the question mark beside the title opens the help
        for this page, and so does {altName("H")}. This guide is a part of the application and needs no connection.
      </p>
      {examples && (
        <>
          <h2 className="pt-2 text-base font-semibold">Step by step</h2>
          {list(examples.topic.parts.map((part) => ({ topic: examples.topic, part })))}
        </>
      )}
      <h2 className="pt-2 text-base font-semibold">Often needed</h2>
      {list(OFTEN.flatMap((address) => findPlace(address) ?? []))}
    </div>
  );
}

/** The user guide, by topic and with a search. What is typed there is not in the address, which browsers keep. */
export function HelpPage() {
  const { topic: id } = useParams();
  const { hash, key } = useLocation();
  const [typed, setTyped] = useState("");
  const text = useRef<HTMLDivElement>(null);
  const place = id === undefined ? null : findPlace(`${id}${hash}`);
  const partId = place?.part?.id;

  useEffect(() => {
    if (text.current === null) return;
    if (partId === undefined) text.current.scrollTop = 0;
    else text.current.querySelector(`#help-${CSS.escape(partId)}`)?.scrollIntoView();
  }, [id, partId, key]); // the key, because a second click on the same link leads there again

  if (id !== undefined && place === null) return <MissingPage />;
  return (
    <Page title="Help" fillsWindow>
      <div className="mt-2 grid min-h-0 flex-1 grid-cols-[17rem_1fr] gap-6 max-md:grid-cols-1 max-md:grid-rows-[auto_1fr]">
        <div className="flex min-h-0 flex-col max-md:max-h-60">
          <SearchField label="Search the guide" autoFocus className="w-full" value={typed} onChange={setTyped} />
          <nav aria-label="Topics" className="min-h-0 flex-1 overflow-y-auto pb-4">
            {typed.trim() === "" ? <Topics now={place?.topic ?? null} /> : <Results typed={typed} />}
          </nav>
        </div>
        <div ref={text} tabIndex={0} role="region" aria-label="Guide" className="min-h-0 overflow-y-auto pr-2 pb-10 outline-offset-2">
          {place === null ? <Overview /> : (
            <GuideText
              topic={place.topic}
              words={wordsOf(typed)}
              link={showLink}
              title={<h2 className="text-lg font-semibold tracking-tight">{place.topic.title}</h2>}
            />
          )}
        </div>
      </div>
    </Page>
  );
}
