// The validator for known-errors/0.1 (protocol/known-errors-0.1.md). Returns a list of problems;
// an empty list means the file may be published.
import { cleanMessage, normalizeName } from "./parser.js";
import { versionMatches } from "./versions.js";

export const KINDS = ["removed-attribute", "removed-keyword", "removed-import", "removed-value", "removed-option", "caller-incompatibility", "usage-error"];
export const MAX_FILE_BYTES = 256 * 1024;

const plain = v => !!v && typeof v === "object" && !Array.isArray(v);

export function validateRegistry(data) {
  const errors = [];
  const fail = (where, why) => errors.push(`${where}: ${why}`);
  const text = (v, where, max = 500) => {
    if (typeof v !== "string" || !v || v.length > max) fail(where, `needs text of 1 to ${max} characters`);
    else if (/<\/?[a-z!][^>]*>|<[a-z][\w-]*[\s/]+[\w-]+\s*=/i.test(v)) fail(where, "HTML is not allowed");
  };
  const object = (v, where, required, optional = []) => {
    if (!plain(v)) { fail(where, "needs an object"); return false; }
    for (const key of required) if (v[key] === undefined) fail(where, `missing ${key}`);
    for (const key of Object.keys(v)) if (!required.includes(key) && !optional.includes(key)) fail(where, `unknown field ${key.slice(0, 40)}`);
    return true;
  };
  const list = (v, where, min, max, each) => {
    if (!Array.isArray(v) || v.length < min || v.length > max) fail(where, `needs a list of ${min} to ${max}`);
    else v.forEach((item, i) => each(item, `${where}[${i}]`));
  };
  const range = (v, where) => {
    text(v, where, 100);
    try { versionMatches("1", v); } catch { fail(where, "unsupported version range"); }
  };
  const ranges = (v, where) => {
    if (!plain(v)) return fail(where, "needs an object of name and version range");
    for (const [name, value] of Object.entries(v)) {
      if (normalizeName(name) !== name) fail(where, "package names are lower case with hyphens");
      range(value, `${where}.${name.slice(0, 40)}`);
    }
  };
  const link = (v, where) => {
    text(v, where, 2000);
    const url = URL.canParse(v) ? new URL(v) : null;
    if (!url || url.protocol !== "https:" || url.username || url.password) fail(where, "needs a plain https link");
  };

  if (!object(data, "file", ["schema", "package", "import_names", "publisher", "license", "updated", "entries"], ["report"])) return errors;
  if (new TextEncoder().encode(JSON.stringify(data)).length > MAX_FILE_BYTES) fail("file", "larger than 256 KB");
  if (data.schema !== "known-errors/0.1") fail("schema", "must be known-errors/0.1");
  text(data.package, "package", 100);
  if (typeof data.package === "string" && normalizeName(data.package) !== data.package) fail("package", "lower case with hyphens");
  list(data.import_names, "import_names", 1, 10, (v, w) => text(v, w, 100));
  if (object(data.publisher, "publisher", ["name", "affiliation"])) {
    text(data.publisher.name, "publisher.name", 100);
    text(data.publisher.affiliation, "publisher.affiliation", 100);
  }
  text(data.license, "license", 100);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(data.updated)) fail("updated", "needs YYYY-MM-DD");
  if (data.report !== undefined && data.report !== null) link(data.report, "report");

  const ids = new Set();
  list(data.entries, "entries", 0, 500, (e, at) => {
    if (!object(e, at, ["id", "kind", "symbols", "signatures", "applies_when", "summary", "fixes", "sources"], ["still_wrong_if", "tested"])) return;
    if (!/^[a-z0-9-]{1,100}$/.test(e.id)) fail(`${at}.id`, "lower case letters, digits and hyphens");
    if (ids.has(e.id)) fail(`${at}.id`, "used twice");
    ids.add(e.id);
    if (!KINDS.includes(e.kind)) fail(`${at}.kind`, "unknown kind");
    list(e.symbols, `${at}.symbols`, 1, 20, (v, w) => text(v, w, 200));
    list(e.signatures, `${at}.signatures`, 1, 20, (s, w) => {
      if (!object(s, w, ["error_type", "contains"])) return;
      text(s.error_type, `${w}.error_type`, 100);
      list(s.contains, `${w}.contains`, 1, 5, (v, x) => {
        text(v, x, 200);
        // otherwise it could never appear in a message that was actually sent
        if (typeof v === "string" && cleanMessage(v) !== v) fail(x, "would be cleaned away or cut off before sending");
      });
    });
    if (object(e.applies_when, `${at}.applies_when`, ["package_version"], ["dependencies"])) {
      range(e.applies_when.package_version, `${at}.applies_when.package_version`);
      if (e.applies_when.dependencies !== undefined) ranges(e.applies_when.dependencies, `${at}.applies_when.dependencies`);
    }
    text(e.summary, `${at}.summary`);
    list(e.fixes, `${at}.fixes`, 1, 5, (f, w) => {
      if (!object(f, w, ["text", "origin"], ["before", "after", "warning", "requires", "recipe"])) return;
      text(f.text, `${w}.text`);
      if (!["documented", "publisher-tested"].includes(f.origin)) fail(`${w}.origin`, "documented or publisher-tested");
      for (const key of ["before", "after", "warning"]) if (f[key] !== undefined) text(f[key], `${w}.${key}`);
      if (f.requires !== undefined) ranges(f.requires, `${w}.requires`);
      if (f.recipe !== undefined && object(f.recipe, `${w}.recipe`, ["kind", "from", "to"])) {
        for (const key of ["kind", "from", "to"]) text(f.recipe[key], `${w}.recipe.${key}`, 200);
      }
    });
    list(e.sources, `${at}.sources`, 1, 5, (s, w) => {
      if (!object(s, w, ["url"], ["section"])) return;
      link(s.url, `${w}.url`);
      if (s.section !== undefined) text(s.section, `${w}.section`);
    });
    if (e.still_wrong_if !== undefined && object(e.still_wrong_if, `${at}.still_wrong_if`, ["strict"], ["attribute", "keyword", "value"])) {
      if (typeof e.still_wrong_if.strict !== "boolean") fail(`${at}.still_wrong_if.strict`, "true or false");
      for (const key of ["attribute", "keyword", "value"]) if (e.still_wrong_if[key] !== undefined) text(e.still_wrong_if[key], `${at}.still_wrong_if.${key}`, 100);
    }
    if (e.tested !== undefined && object(e.tested, `${at}.tested`, ["date", "fails_on", "works_on", "fix_ran_on"])) {
      if (e.tested.date !== null && !/^\d{4}-\d{2}-\d{2}$/.test(e.tested.date)) fail(`${at}.tested.date`, "null or YYYY-MM-DD");
      for (const key of ["fails_on", "works_on", "fix_ran_on"]) list(e.tested[key], `${at}.tested.${key}`, 0, 20, (v, w) => text(v, w, 100));
    }
  });
  return errors;
}
