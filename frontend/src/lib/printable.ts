import { api } from "./api";

/**
 * Open a server-rendered page (printable STR, NCRP pack) in a new tab. Those routes need the
 * bearer token, so a plain link would get 401: fetch the HTML, then open it from a blob URL.
 * The server escapes every value it renders.
 */
export async function openPrintable(path: string) {
  const html = await api.html(path);
  const url = URL.createObjectURL(new Blob([html], { type: "text/html" }));
  window.open(url, "_blank");
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
