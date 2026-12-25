import test from "node:test";
import assert from "node:assert/strict";
import { checkPackage, checkSource } from "../scripts/check-compliance.ts";

for (const bad of [
  'headers.Cookie = "POESESSID=x"',
  'const u = "https://www.pathofexile.com/api/trade2/search"',
  'open("/proc/123/mem")',
  "ydotool key 28",
  'await fetch("https://example.com")',
  'import https from "node:https"',
  'import "node:net"',
  'export * from "left-pad"',
  'await import("node:child_process")',
  "await import(name)",
]) test(`bloquea: ${bad}`, () => assert.notDeepEqual(checkSource(bad), []));

test("acepta código local normal", () =>
  assert.deepEqual(checkSource('import { join } from "node:path";\nimport { x } from "./x.ts";'), []));

test("bloquea dependencias", () => {
  assert.deepEqual(checkPackage("{}"), []);
  assert.equal(checkPackage('{"dependencies":{"x":"1"}}').length, 1);
});
