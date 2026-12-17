// Render python/chest_sdk/page.js, the browser client of realtime
// (client/src/realtime-client.ts) as one module a page imports as it is: a
// tool written in Python has no npm package nor bundler, it serves this file
// (chest_sdk.realtime.page_client). Never edited there.
//
//   node scripts/page-client.mjs           (npm run page-client) render
//   node scripts/page-client.mjs --check   fail when the file differs
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const source = "client/src/realtime-client.ts";
const page = new URL("../python/chest_sdk/page.js", import.meta.url);
const { outputFiles: [file] } = await build({
  absWorkingDir: fileURLToPath(new URL("..", import.meta.url)),
  entryPoints: [source],
  format: "esm",
  // The oldest browsers a Chest serves.
  target: ["safari15.4", "chrome100", "edge100", "firefox104"],
  banner: { js: `// Generated from ${source} of the Chest SDK (npm run page-client): change that, not this file.` },
  write: false,
});
if (!process.argv.includes("--check")) writeFileSync(page, file.text);
else if (readFileSync(page, "utf8") !== file.text) {
  console.error(`python/chest_sdk/page.js is not ${source}: npm run page-client`);
  process.exitCode = 1;
}
