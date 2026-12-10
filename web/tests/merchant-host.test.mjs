// Run with `npm test` (node --test). Node strips the types from the .ts module it imports.
import assert from "node:assert/strict";
import { test } from "node:test";

import { guestPageUrl, merchantSlugFromHost, normaliseDomain } from "../src/lib/merchant-host.ts";

const ROOT = "sarthivoice.in";

test("a brand subdomain names its restaurant", () => {
  assert.equal(merchantSlugFromHost("the-fusion-kitchen.sarthivoice.in", ROOT), "the-fusion-kitchen");
  assert.equal(merchantSlugFromHost("Fusion.SarthiVoice.in:443", ROOT), "fusion");
  assert.equal(merchantSlugFromHost("fusion.sarthivoice.in.", ROOT), "fusion");
});

test("our own hosts are never a restaurant", () => {
  for (const host of ["sarthivoice.in", "www.sarthivoice.in", "dev.sarthivoice.in", "api.sarthivoice.in", "admin.sarthivoice.in"]) {
    assert.equal(merchantSlugFromHost(host, ROOT), null, host);
  }
});

test("other domains, deeper subdomains and odd labels pass through", () => {
  assert.equal(merchantSlugFromHost("sarthi-ai-voice.vercel.app", ROOT), null);
  assert.equal(merchantSlugFromHost("localhost:3000", ROOT), null);
  assert.equal(merchantSlugFromHost("x.dev.sarthivoice.in", ROOT), null);
  assert.equal(merchantSlugFromHost("evilsarthivoice.in", ROOT), null);
  assert.equal(merchantSlugFromHost("-bad.sarthivoice.in", ROOT), null);
  assert.equal(merchantSlugFromHost("bad_name.sarthivoice.in", ROOT), null);
  assert.equal(merchantSlugFromHost(null, ROOT), null);
});

test("no merchant domain set means no rewriting at all", () => {
  assert.equal(merchantSlugFromHost("fusion.sarthivoice.in", ""), null);
  assert.equal(normaliseDomain(undefined), "");
  assert.equal(normaliseDomain(" .SarthiVoice.in. "), "sarthivoice.in");
});

test("guest links use the subdomain only when a merchant domain is set", () => {
  assert.equal(guestPageUrl("fusion", { rootDomain: ROOT }), "https://fusion.sarthivoice.in/");
  assert.equal(guestPageUrl("fusion", { rootDomain: ROOT, table: "5" }), "https://fusion.sarthivoice.in/?table=5");
  assert.equal(guestPageUrl("fusion", { origin: "https://x.test" }), "https://x.test/r/fusion");
  assert.equal(guestPageUrl("fusion", { table: "T 1" }), "/r/fusion?table=T%201");
  assert.equal(guestPageUrl("dev", { rootDomain: ROOT }), "/r/dev");
});
