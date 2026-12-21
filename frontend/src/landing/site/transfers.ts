/** Twelve transfers for the home page's drum. Every row was read on 21 Dec 2026 from the scored test
 *  split (`data/processed/transactions.parquet` joined to `scores_primary_test.parquet`): Rupee to
 *  Rupee, sender and receiver different. Four are labelled laundering in the dataset and scored high by
 *  the live model; eight are labelled normal. Synthetic data (IBM AML HI-Small). Account ids are
 *  showcase pseudonyms ("ACC-" + 4 base32 chars of sha256("showcase:" + account id)), not the app's
 *  case-scoped aliases. `id` is the first 8 hex chars of the transaction hash. */

export type Transfer = {
  id: string;
  /** Dataset time, as stored (no zone). */
  at: string;
  from: string;
  to: string;
  /** Amount paid, in rupees. */
  amount: number;
  /** The dataset's payment format. */
  format: "ACH" | "Cheque" | "Credit Card" | "Wire" | "Cash";
  score: number;
  laundering: boolean;
};

/** Drum order, top to bottom. The card at index 1 faces the visitor when the drum comes to rest. */
export const TRANSFERS: Transfer[] = [
  { id: "ee6a8b0a", at: "2022-09-09 10:37", from: "ACC-QCI4", to: "ACC-LGTW", amount: 626081.07, format: "Cheque", score: 0.0, laundering: false },
  { id: "7d519fbe", at: "2022-09-09 04:38", from: "ACC-35V6", to: "ACC-7AW4", amount: 118138.68, format: "ACH", score: 0.9777, laundering: true },
  { id: "c1dc3751", at: "2022-09-10 20:22", from: "ACC-BC4Q", to: "ACC-VPRE", amount: 103511.45, format: "Credit Card", score: 0.0, laundering: false },
  { id: "3b7f2230", at: "2022-09-09 12:50", from: "ACC-5PZC", to: "ACC-YZLA", amount: 1081839.8, format: "Wire", score: 0.0, laundering: false },
  { id: "ccbb13c9", at: "2022-09-09 12:21", from: "ACC-ZURR", to: "ACC-EVCQ", amount: 640426.23, format: "ACH", score: 0.936, laundering: true },
  { id: "e70b9af4", at: "2022-09-09 21:04", from: "ACC-YR6N", to: "ACC-LM5R", amount: 11283.68, format: "Cheque", score: 0.0001, laundering: false },
  { id: "6e6fe421", at: "2022-09-09 02:28", from: "ACC-HVJD", to: "ACC-HVM5", amount: 1441729.4, format: "Cash", score: 0.0, laundering: false },
  { id: "28682360", at: "2022-09-10 13:12", from: "ACC-OQOX", to: "ACC-NGTU", amount: 1084383.79, format: "ACH", score: 0.8943, laundering: true },
  { id: "e1dc425b", at: "2022-09-09 06:55", from: "ACC-YEPH", to: "ACC-GMBM", amount: 522659.97, format: "Credit Card", score: 0.0, laundering: false },
  { id: "32d344f9", at: "2022-09-09 15:07", from: "ACC-RBOF", to: "ACC-5SHO", amount: 242629.72, format: "ACH", score: 0.0237, laundering: false },
  { id: "39f8ba1c", at: "2022-09-09 08:35", from: "ACC-7D3O", to: "ACC-E6NK", amount: 827583.63, format: "ACH", score: 0.8676, laundering: true },
  { id: "b0406c2e", at: "2022-09-10 17:35", from: "ACC-CWZG", to: "ACC-U4TX", amount: 26495.62, format: "ACH", score: 0.0047, laundering: false },
];

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2022-09-09 04:38" -> "9 Sep 2022, 04:38" (read as written, no time zone applied). */
export function when(at: string): string {
  const [d, t] = at.split(" ");
  const [y, m, day] = d.split("-").map(Number);
  return `${day} ${MONTHS[m - 1]} ${y}, ${t}`;
}

/** Indian digit grouping: 1081839.8 -> "₹10,81,839.80". */
export function rupees(n: number): string {
  return "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
