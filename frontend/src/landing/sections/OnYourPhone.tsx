import { ILLUSTRATIVE, money, STORY } from "../story";

// The STR's own disclaimer, as fraudlens/workflow/str_draft.py writes it on every draft.
const DISCLAIMER =
  "Generated draft that mirrors the content of an FIU-IND STR. Not an official format; the Principal Officer completes and files it.";

/** The reviewer's STR sign-off in a 390-px phone frame, drawn with the STR page's own classes and
 *  the demo case's values. Mirrors the phone layout of Task 11.6 (Task 11.8 may swap in a capture). */
export function OnYourPhone() {
  const typology = STORY.typology.charAt(0) + STORY.typology.slice(1).toLowerCase();
  return (
    <section className="pitch" aria-labelledby="on-your-phone">
      <div className="wrap pitch-wrap pitch-split">
        <div className="pitch-head">
          <h2 id="on-your-phone">STR sign-off on the reviewer's phone</h2>
          <p>
            The reviewer opens the draft STR, reads the grounds and citations, and signs off from the phone.
            The four-eyes rule holds there too.
          </p>
        </div>
        <div className="phone-col">
        <div className="ui phone" role="img"
          aria-label={`A draft STR for case ${STORY.caseNo} on a phone, with the reviewer's sign-off button`}>
          <header className="band">
            <div className="band-top"><p className="band-title">Draft STR</p></div>
            <dl className="micr">
              <div><dt>Case</dt><dd>Case {STORY.caseNo}</dd></div>
              <div><dt>Account</dt><dd className="id">{STORY.account}</dd></div>
              <div><dt>Prepared by</dt><dd>{STORY.deciderInitials}</dd></div>
              <div><dt>Status</dt><dd>Draft</dd></div>
            </dl>
          </header>
          <div className="str-doc">
            <p className="str-disclaimer">{DISCLAIMER}</p>
            <div className="sec">
              <p className="label">Typology</p>
              <p><b>{typology}</b> {STORY.hops} hops out of {STORY.account}</p>
            </div>
            <div className="sec">
              <p className="label">Transactions</p>
              <p className="tn">Alert transaction, {money(STORY.amount.value, STORY.amount.currency)}</p>
            </div>
            <div className="sec">
              <p className="label">Citations</p>
              <ul className="cites">
                {STORY.citations.map((c) => <li key={c} className="cite"><span className="id">{c}</span></li>)}
              </ul>
            </div>
          </div>
          <footer className="decide">
            <p>{STORY.deciderInitials} approved this escalation. You sign it off as the second reviewer (four-eyes rule).</p>
            <div className="decide-row">
              <span className="btn">Return to analyst</span>
              <span className="btn btn-primary">Sign off STR</span>
            </div>
          </footer>
        </div>
        <p className="landing-caption">{ILLUSTRATIVE.phone}</p>
        </div>
      </div>
    </section>
  );
}
