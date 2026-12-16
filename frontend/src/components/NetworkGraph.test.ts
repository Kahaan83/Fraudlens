import { hopsFromSubject } from "./NetworkGraph";

test("hops count outward from the subject in both edge directions", () => {
  const hops = hopsFromSubject({
    nodes: [{ id: "S", subject: true }, { id: "A" }, { id: "B" }, { id: "C" }, { id: "Z" }],
    edges: [{ source: "A", target: "S" }, { source: "S", target: "B" }, { source: "B", target: "C" }],
  });
  expect(Object.fromEntries(hops)).toEqual({ S: 0, A: 1, B: 1, C: 2 });
});
