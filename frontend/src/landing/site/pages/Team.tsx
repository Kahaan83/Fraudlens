import { SITE } from "../site";

export function Team() {
  return (
    <>
      <section className="page-hero">
        <div className="wrap narrow">
          <h1 className="enter">Who built FraudLens</h1>
          <p className="lede enter" style={{ animationDelay: "90ms" }}>
            {SITE.team}, two students, for {SITE.course}.{" "}
            {SITE.booth === "—" ? "Come and find us at the booth." : `Find us at booth ${SITE.booth}.`}
          </p>
        </div>
      </section>

      <section className="sect" aria-labelledby="people-h">
        <div className="wrap team-grid">
          <div>
            <h2 id="people-h" className="sr-only">The team</h2>
            <ul className="people">
              {SITE.people.map((p) => (
                <li key={p.name}>
                  <span className="initials" aria-hidden="true">{p.name.split(" ").map((w) => w[0]).join("")}</span>
                  <div>
                    <h3>{p.name}</h3>
                    <p>{p.role}</p>
                  </div>
                </li>
              ))}
            </ul>
            <ul className="links">
              <li>
                <a href={SITE.repo} target="_blank" rel="noreferrer">
                  <span className="links-k">Code</span>
                  <span className="links-v">github.com/Kahaan83/Fraudlens</span>
                  <span aria-hidden="true" className="links-go">↗</span>
                </a>
              </li>
              <li>
                <a href={SITE.slides} target="_blank" rel="noreferrer">
                  <span className="links-k">Slides</span>
                  <span className="links-v">FraudLens deck (PDF, 9 slides)</span>
                  <span aria-hidden="true" className="links-go">↗</span>
                </a>
              </li>
              <li>
                <a href={`mailto:${SITE.email}`}>
                  <span className="links-k">Email</span>
                  <span className="links-v">{SITE.email}</span>
                  <span aria-hidden="true" className="links-go">→</span>
                </a>
              </li>
            </ul>
          </div>
          <figure className="qr">
            <img src="/qr-site.svg" width="220" height="220" alt={`QR code for ${SITE.url}`} />
            <figcaption>
              <span className="mono">{SITE.url.replace("https://", "").replace(/\/$/, "")}</span>
              Scan to open this site on your phone.
            </figcaption>
          </figure>
        </div>
      </section>
    </>
  );
}
