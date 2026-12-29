// Shared by the library sites (matching) and the hub (checking replies). Plain string
// comparison only: a registry file is data, so no regex or code from it ever runs.

import { versionMatches } from "./versions.js";

export { versionMatches };
export const REQUEST_KEYS = ["schema", "package", "version", "python", "error_type", "symbol", "message", "dependencies"];
// Sent without asking again after "always". Any other field needs its own yes.
export const DEFAULT_KEYS = ["schema", "package", "version", "python", "error_type", "symbol"];
// The libraries a request may name in `dependencies`; action schemas cannot take arbitrary keys.
// shortcut: a fixed list of common NumPy callers, extend it when an entry needs another one.
export const DEPENDENCY_NAMES = ["pandas", "scipy", "matplotlib", "seaborn", "scikit-learn", "scikit-image", "xarray",
  "numba", "statsmodels", "opencv-python", "tensorflow", "torch", "jax", "h5py", "pyarrow", "astropy", "dask", "polars"];
export const RESULTS = ["match", "no_match", "other_version", "version_unknown", "unsupported_version",
  "ambiguous_match", "environment_unknown", "registry_unavailable", "registry_invalid"];

const plain = value => !!value && typeof value === "object" && !Array.isArray(value);
const isText = (value, max = 500) => typeof value === "string" && value.length > 0 && value.length <= max;
const lastPart = name => name.split(".").pop();

// Is this the same error? The symbol must agree when one is given. A message, when given, must
// hold every `contains` string of one signature of the same error type.
function sameError(entry, request) {
  if (!request.symbol && !request.message) return false;
  if (request.symbol) {
    // Chat models often send "trapz" or "np.trapz" for numpy.trapz, so those count as the full name.
    const name = String(request.symbol).replace(/^(np|pd|sns)\./, (_, short) => ({ np: "numpy.", pd: "pandas.", sns: "seaborn." })[short]);
    if (!entry.symbols.includes(name) && !entry.symbols.includes(request.package + "." + name)) return false;
  }
  return entry.signatures.some(s => lastPart(s.error_type) === lastPart(request.error_type)
    && (!request.message || s.contains.every(part => request.message.includes(part))));
}

// "fits", or the result that explains why not. Throws on a range it cannot read.
function fit(entry, request) {
  if (!request.version) return "version_unknown";
  try { versionMatches(request.version, ">=0"); } catch { return "unsupported_version"; }
  const { package_version: range, dependencies } = entry.applies_when;
  if (!versionMatches(request.version, range)) return "other_version";
  for (const [name, wanted] of Object.entries(dependencies ?? {})) {
    const have = request.dependencies?.[name];
    if (!have) return "environment_unknown";
    try { versionMatches(have, ">=0"); } catch { return "unsupported_version"; }
    if (!versionMatches(have, wanted)) return "other_version";
  }
  return "fits";
}

export function matchRegistry(registry, request) {
  const same = registry.package === request.package ? registry.entries.filter(e => sameError(e, request)) : [];
  if (!same.length) return { result: "no_match", entries: [] };
  const fits = same.map(entry => fit(entry, request));
  const entries = same.filter((_, i) => fits[i] === "fits").slice(0, 5);
  if (entries.length) return { result: entries.length > 1 ? "ambiguous_match" : "match", entries };
  return { result: fits.find(f => f !== "other_version") ?? "other_version", entries };
}

const MAX_REPLY_BYTES = 256 * 1024;

// Throws unless the reply answers exactly this request with well-formed entries. Returns a
// new object holding only what was checked, so a partner cannot smuggle text past the page.
export function checkReply(reply, request) {
  const bad = why => { throw new Error(`Reply refused: ${why}.`); };
  const list = (value, max) => Array.isArray(value) && value.length > 0 && value.length <= max;
  const optional = (from, keys) => Object.fromEntries(keys.filter(k => from[k] !== undefined).map(k => [k, from[k]]));
  if (!plain(reply) || reply.schema !== "known-errors-reply/0.1") bad("unknown schema");
  if (new TextEncoder().encode(JSON.stringify(reply)).length > MAX_REPLY_BYTES) bad("it is too large");
  if (!plain(reply.request) || Object.keys(reply.request).length !== Object.keys(request).length
    || Object.entries(request).some(([key, value]) => JSON.stringify(reply.request[key]) !== JSON.stringify(value))) bad("it answers a different request");
  if (reply.package !== request.package) bad("wrong library");
  if (!RESULTS.includes(reply.result)) bad("unknown result");
  const count = reply.entries?.length;
  if (!Array.isArray(reply.entries) || count > 5
    || !(reply.result === "match" ? count === 1 : reply.result === "ambiguous_match" ? count > 1 : count === 0)) bad("bad entry list");
  const entries = reply.entries.map(entry => {
    if (!plain(entry) || !isText(entry.summary) || !list(entry.symbols, 20) || !entry.symbols.every(x => isText(x, 200))
      || !list(entry.signatures, 20) || !entry.signatures.every(x => plain(x) && isText(x.error_type, 100)
        && list(x.contains, 5) && x.contains.every(part => isText(part, 200)))) bad("malformed entry");
    const range = entry.applies_when?.package_version;
    if (!isText(range, 100)) bad("no version range");
    const needs = entry.applies_when.dependencies;
    if (needs !== undefined && (!plain(needs) || Object.keys(needs).length > 5 || !Object.values(needs).every(x => isText(x, 100)))) bad("bad dependency list");
    let fits = false;
    // the version parser's messages quote the partner's text, so they are replaced
    try { fits = sameError(entry, request) && fit(entry, request) === "fits"; } catch { bad("unreadable version range"); }
    if (!fits) bad("the entry does not fit this error or version");
    if (!list(entry.fixes, 5)) bad("bad fix list");
    const fixes = entry.fixes.map(fix => {
      if (!plain(fix) || !isText(fix.text) || !["documented", "publisher-tested"].includes(fix.origin)
        || ["before", "after", "warning"].some(key => fix[key] !== undefined && !isText(fix[key]))) bad("malformed fix");
      return { text: fix.text, origin: fix.origin, ...optional(fix, ["before", "after", "warning"]) };
    });
    if (!list(entry.sources, 5)) bad("no source");
    const sources = entry.sources.map(source => {
      if (!plain(source) || !isText(source.url, 2000) || (source.section !== undefined && !isText(source.section))) bad("malformed source");
      const url = URL.canParse(source.url) ? new URL(source.url) : null;
      if (!url || url.protocol !== "https:" || url.username || url.password) bad("source link is not a plain https link");
      // href is what the browser will open, so it is also what gets shown
      return { url: url.href, ...optional(source, ["section"]) };
    });
    return {
      summary: entry.summary,
      symbols: [...entry.symbols],
      signatures: entry.signatures.map(x => ({ error_type: x.error_type, contains: [...x.contains] })),
      applies_when: { package_version: range, ...(needs && { dependencies: { ...needs } }) },
      fixes,
      sources,
    };
  });
  return { schema: reply.schema, package: reply.package, request: { ...request }, result: reply.result, entries };
}
