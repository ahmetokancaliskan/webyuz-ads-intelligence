/// <reference types="node" />
// Keeps the backend report's rule titles in step with the UI texts (single source:
// i18n/tr.ts + en.ts). Regenerate with: UPDATE_RULE_TITLES=1 pnpm vitest run src/i18n/ruleTitles.test.ts
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { en } from "./en";
import { tr } from "./tr";

const TARGET = resolve(import.meta.dirname, "../../../../backend/src/webyuz_backend/reports/rule_titles.json");

function titles(m: typeof tr) {
  const rules: Record<string, string> = {};
  for (const [id, r] of Object.entries(m.audit.rules)) rules[id] = (r as { title: string }).title;
  for (const [id, r] of Object.entries(m.site.rules)) rules[id] = (r as { title: string }).title;
  for (const [id, r] of Object.entries(m.meta.signal)) rules[id] = (r as { title: string }).title;
  return { rules, severity: m.audit.severity, categories: m.audit.categories };
}

describe("report rule titles", () => {
  it("match the UI texts", () => {
    const expected = JSON.stringify({ tr: titles(tr), en: titles(en) }, null, 1) + "\n";
    if (process.env.UPDATE_RULE_TITLES) writeFileSync(TARGET, expected, "utf-8");
    expect(readFileSync(TARGET, "utf-8")).toBe(expected);
  });
});
