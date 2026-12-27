import { ArrowLeft, CircleQuestionMark } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { altName, isAlt } from "../../lib/keys";
import { Button, IconButton } from "../Button";
import { Dialog, DialogBody, DialogButtons } from "../Dialog";
import { useClose, useDialogs } from "../dialogs";
import { useShortcuts } from "../useShortcuts";
import { addressOf, findPlace, type Place } from "./guide";
import { GUIDE_LINK, GuideText } from "./GuideText";

/** The part of the guide that explains a page, above this page. So nothing that was typed there is lost. */
function HelpDialog({ place: first }: { place: Place }) {
  const close = useClose();
  const [places, setPlaces] = useState([first]);
  const place = places.at(-1) ?? first;
  const text = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const target = place.part && text.current?.querySelector(`#help-${CSS.escape(place.part.id)}`);
    (target ?? text.current)?.scrollIntoView();
  }, [place]);
  return (
    <Dialog title={`Help: ${place.topic.title}`} onClose={close} className="w-200">
      <DialogBody>
        <div ref={text} className="scroll-mt-4">
          <GuideText
            topic={place.topic}
            link={(to, name) => (
              <button type="button" className={GUIDE_LINK} onClick={() => { setPlaces([...places, to]); }}>{name}</button>
            )}
          />
        </div>
      </DialogBody>
      <DialogButtons>
        {places.length > 1 && (
          <Button className="mr-auto" onClick={() => { setPlaces(places.slice(0, -1)); }}>
            <ArrowLeft aria-hidden="true" />
            Back
          </Button>
        )}
        <Link to={addressOf(place)} className={`${GUIDE_LINK} self-center px-2`}>Open the whole guide</Link>
        <Button look="primary" onClick={close}>Close help</Button>
      </DialogButtons>
    </Dialog>
  );
}

/**
 * Opens the help for what is on the screen. The place is a topic of the guide, or one with a heading. In a window, the
 * button says what it is about.
 */
export function HelpButton({ place: address, about }: { place: string; about?: string }) {
  const dialogs = useDialogs();
  const place = findPlace(address);
  if (place === null) return null;
  return (
    <IconButton
      label={about === undefined ? `Help (${altName("H")})` : `Help: ${about}`}
      // On a page, Tab goes on to what the page is for. The help has a key of its own there.
      {...(about === undefined && { tabIndex: -1 })}
      onClick={() => {
        dialogs.open(<HelpDialog place={place} />);
      }}
    >
      <CircleQuestionMark aria-hidden="true" />
    </IconButton>
  );
}

/** The same with the keyboard, for the page. */
export function PageHelp({ place: address }: { place: string }) {
  const dialogs = useDialogs();
  useShortcuts([{
    fits: (event) => isAlt(event, "H"),
    run: () => {
      const place = findPlace(address);
      if (place) dialogs.open(<HelpDialog place={place} />);
    },
  }]);
  return <HelpButton place={address} />;
}
