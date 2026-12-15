/** A page whose task has not landed yet (Tasks 8.2, 8.4, 8.6 replace these). */
export function Placeholder({ title }: { title: string }) {
  return (
    <main className="page">
      <h1>{title}</h1>
      <p className="page-lede">This page is not built yet.</p>
    </main>
  );
}
