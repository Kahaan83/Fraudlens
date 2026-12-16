// The data is Indian bank traffic: show India time on every machine, CI included. Numeric parts
// only, then our own month names: ICU builds disagree on short months ("Sep" or "Sept").
const PARTS = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata", day: "2-digit", month: "numeric", year: "numeric",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function parts(iso: string) {
  return Object.fromEntries(PARTS.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
}

/** "2022-09-08T19:17:00Z" -> "09 Sep 2022, 00:47" (IST). */
export function istTime(iso: string) {
  const p = parts(iso);
  return `${p.day} ${MONTHS[Number(p.month) - 1]} ${p.year}, ${p.hour}:${p.minute}`;
}

/** "2022-09-08T19:17:00Z" -> "00:47" (IST). */
export function istClock(iso: string) {
  const p = parts(iso);
  return `${p.hour}:${p.minute}`;
}

/** A calendar date with no time zone: "2005-07-01" -> "01 Jul 2005". */
export function calendarDate(ymd: string) {
  const [y, m, d] = ymd.split("-");
  return `${d} ${MONTHS[Number(m) - 1]} ${y}`;
}

/** "FAN-OUT" -> "Fan-out", "needs_more_info" -> "Needs more info". */
export function sentenceCase(word: string) {
  const lower = word.toLowerCase().replace(/_/g, " ");
  return lower.charAt(0).toUpperCase() + lower.slice(1);
}
