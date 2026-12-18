#!/usr/bin/env node
// Run after `vite build` (npm run check:chunks). Fails when:
//  - a chunk outside the landing page's own lazy chunks holds three, @react-three or gsap;
//  - a source file outside src/landing imports them;
//  - the entry chunk's gzip size is more than 5 KB above the baseline below.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { gzipSync } from "node:zlib";

// Entry chunk gzip size (node zlib, default level) measured with `npm run build` at commit 2e49e1c
// (build/p11-landing-mobile, before the 3D deps were added): index-CIt7pjA_.js, 326972 B raw.
const ENTRY_GZIP_BASELINE = 98917;
const ALLOWED_GROWTH = 5 * 1024;
const HEAVY = /[\\/]node_modules[\\/](three|@react-three[\\/][^\\/]+|gsap)[\\/]/;
const HEAVY_IMPORT = /from\s+["'](three|@react-three\/[^"']+|gsap)(\/[^"']*)?["']|import\(\s*["'](three|@react-three\/[^"']+|gsap)(\/[^"']*)?["']\s*\)/;

const root = new URL("..", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const dist = join(root, "dist");
const failures = [];

let chunks;
try {
  chunks = JSON.parse(readFileSync(join(dist, "chunk-modules.json"), "utf8"));
} catch {
  console.error("check-chunks: dist/chunk-modules.json is missing; run `npm run build` first.");
  process.exit(1);
}
const byFile = new Map(chunks.map((c) => [c.file, c]));
const entry = chunks.find((c) => c.isEntry);
const landing = chunks.find((c) => c.facade && /src[\\/]landing[\\/]Landing\.tsx$/.test(c.facade));
if (!entry || !landing) {
  console.error("check-chunks: could not find the entry chunk or the Landing chunk.");
  process.exit(1);
}

function closure(start, follow, stopAt = new Set()) {
  const seen = new Set();
  const stack = [start.file];
  while (stack.length) {
    const f = stack.pop();
    if (seen.has(f) || stopAt.has(f)) continue;
    seen.add(f);
    const c = byFile.get(f);
    if (c) for (const next of follow(c)) stack.push(next);
  }
  return seen;
}
// Chunks the app loads up front, and chunks only the landing page reaches (not through the app's own).
const upFront = closure(entry, (c) => c.imports);
const landingOnly = closure(landing, (c) => [...c.imports, ...c.dynamicImports], upFront);

for (const c of chunks) {
  const heavy = c.modules.filter((m) => HEAVY.test(m));
  if (heavy.length && !landingOnly.has(c.file)) {
    failures.push(`${c.file} is not a landing-only chunk but holds ${heavy.length} three/gsap modules, e.g. ${heavy[0]}`);
  }
}

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : /\.(ts|tsx)$/.test(name) ? [p] : [];
  });
}
const src = join(root, "src");
for (const file of walk(src)) {
  const rel = relative(src, file).split(sep).join("/");
  if (rel.startsWith("landing/")) continue;
  if (HEAVY_IMPORT.test(readFileSync(file, "utf8"))) failures.push(`src/${rel} imports three/gsap outside src/landing`);
}

const entryGzip = gzipSync(readFileSync(join(dist, entry.file))).length;
const growth = entryGzip - ENTRY_GZIP_BASELINE;
console.log(`entry ${entry.file}: ${entryGzip} B gzip (baseline ${ENTRY_GZIP_BASELINE} B, ${growth >= 0 ? "+" : ""}${growth} B)`);
console.log(`landing-only chunks: ${[...landingOnly].join(", ")}`);
if (growth > ALLOWED_GROWTH) failures.push(`entry chunk grew ${growth} B gzip, more than ${ALLOWED_GROWTH} B`);

if (failures.length) {
  for (const f of failures) console.error(`FAIL ${f}`);
  process.exit(1);
}
console.log("check-chunks: OK");
