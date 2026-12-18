import { useState } from "react";
import { useNavigate } from "react-router-dom";

import "./landing.css";
import { liveDemoOnline } from "./liveDemo";
import { ScrollStory } from "./ScrollStory";
import { Close } from "./sections/Close";
import { Guardrails } from "./sections/Guardrails";
import { HowItWorks } from "./sections/HowItWorks";
import { OnYourPhone } from "./sections/OnYourPhone";
import { Results } from "./sections/Results";

type Where = "top" | "close";

export default function Landing() {
  const navigate = useNavigate();
  const [checking, setChecking] = useState<Where | null>(null);
  // The offline note shows beside the button that was pressed.
  const [offline, setOffline] = useState<Where | null>(null);

  async function seeItWork(where: Where) {
    setChecking(where);
    setOffline(null);
    const online = await liveDemoOnline();
    setChecking(null);
    if (online) navigate("/login");
    else setOffline(where);
  }

  const noteFor = (where: Where) =>
    checking === where ? "Checking the live demo…" : offline === where ? "The live demo is offline. Try again later." : "";

  return (
    <main className="landing">
      <header className="landing-top nav">
        <span className="brand">FraudLens</span>
        <div className="top-action">
          <p className="landing-note" role="status">{noteFor("top")}</p>
          <button className="btn btn-primary" onClick={() => void seeItWork("top")} disabled={checking !== null}>See it work</button>
        </div>
      </header>
      <ScrollStory
        intro={
          <>
            <h1>AML investigation for Indian banks</h1>
            <p className="intro-sub">
              FraudLens investigates each flagged transaction the way your analyst would, cites every claim and
              leaves the decision to a named person.
            </p>
          </>
        }
      />
      <HowItWorks />
      <Guardrails />
      <OnYourPhone />
      <Results />
      <Close onSeeItWork={() => void seeItWork("close")} checking={checking !== null} note={noteFor("close")} />
    </main>
  );
}
