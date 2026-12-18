import { useState } from "react";
import { useNavigate } from "react-router-dom";

import "./landing.css";
import { liveDemoOnline } from "./liveDemo";
import { StoryStills } from "./StoryStills";

export default function Landing() {
  const navigate = useNavigate();
  const [checking, setChecking] = useState(false);
  const [offline, setOffline] = useState(false);

  async function seeItWork() {
    setChecking(true);
    setOffline(false);
    const online = await liveDemoOnline();
    setChecking(false);
    if (online) navigate("/login");
    else setOffline(true);
  }

  return (
    <main className="landing">
      <header className="landing-top">
        <span className="brand">FraudLens</span>
        <button className="btn btn-primary" onClick={seeItWork} disabled={checking}>See it work</button>
      </header>
      <p className="landing-note" role="status">
        {offline ? "The live demo is offline. Try again later." : ""}
      </p>
      <StoryStills />
      <p className="landing-data">Synthetic data: IBM AML HI-Small, pseudonymised.</p>
    </main>
  );
}
