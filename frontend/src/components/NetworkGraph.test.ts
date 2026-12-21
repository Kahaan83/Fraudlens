import { hopsFromSubject, tidyGraph } from "./NetworkGraph";

test("hops count outward from the subject in both edge directions", () => {
  const hops = hopsFromSubject({
    nodes: [{ id: "S", subject: true }, { id: "A" }, { id: "B" }, { id: "C" }, { id: "Z" }],
    edges: [{ source: "A", target: "S" }, { source: "S", target: "B" }, { source: "B", target: "C" }],
  });
  expect(Object.fromEntries(hops)).toEqual({ S: 0, A: 1, B: 1, C: 2 });
});

test("a shortened id is matched to its node; edges to nowhere and repeats are dropped", () => {
  // Case 1's real report: an edge to `H44P` when the node is `ACC-H44P` blanked the page.
  const node = (id: string) => ({ id, account_key: null, subject: false });
  const tidy = tidyGraph({
    nodes: [node("ACC-BRLW"), node("ACC-H44P"), node("ACC-H44P")],
    edges: [
      { source: "ACC-BRLW", target: "H44P" },
      { source: "ACC-BRLW", target: "ACC-H44P" },
      { source: "ACC-BRLW", target: "ZZZZ" },
    ],
    highlighted_patterns: [],
  });
  expect(tidy.nodes.map((n) => n.id)).toEqual(["ACC-BRLW", "ACC-H44P"]);
  expect(tidy.edges).toEqual([{ source: "ACC-BRLW", target: "ACC-H44P" }]);
});
