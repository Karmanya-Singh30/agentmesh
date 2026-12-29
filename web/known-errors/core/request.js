// Builds the request each library site would get. Shared by the hub and the entry checker.
import { DEPENDENCY_NAMES } from "./known-errors.js";
import { packageName } from "./parser.js";
import { parseVersion } from "./versions.js";

// symbol: identifiers only, so a stray sentence or path typed on the page is never sent.
// asCaller: the site also has entries for errors raised inside another library it calls.
// shortcut: only seaborn has such entries, so no other site is told about a paste it can't answer.
export const SITES = {
  numpy: {
    project: "NumPy", origin: "https://unofficial-numpy-errors.pages.dev", localPort: 8081,
    releaseNotes: "https://numpy.org/doc/stable/release.html",
    symbol: /^numpy(\.\w+)+$/,
  },
  pandas: {
    project: "pandas", origin: "https://unofficial-pandas-errors.pages.dev", localPort: 8082,
    releaseNotes: "https://pandas.pydata.org/docs/whatsnew/index.html",
    symbol: /^((pandas|DataFrame|Series|NDFrame)(\.\w+)+(\(\w+\))?|mode\.use_inf_as_(na|null)|use_inf_as_(na|null)|freq=\w{1,5}|append|iteritems|fillna(\(method\))?)$/,
  },
  seaborn: {
    project: "seaborn", origin: "https://unofficial-seaborn-errors.pages.dev", localPort: 8083,
    releaseNotes: "https://seaborn.pydata.org/whatsnew/index.html",
    symbol: /^(seaborn(\.\w+)+|(mode\.)?use_inf_as_(na|null))$/,
    asCaller: true,
  },
  // First-party. PyPI's "agentmesh" is someone else's, so the name alone never picks it: "proof" is
  // the Known Errors link this AgentMesh puts in its own package metadata.
  agentmesh: {
    project: "AgentMesh", origin: "https://karmanya-singh30.github.io/agentmesh/known-errors", localPort: 8084,
    releaseNotes: "https://github.com/Karmanya-Singh30/agentmesh/commits/main",
    symbol: /^agentmesh(\.\w+)+$/,
    proof: "https://karmanya-singh30.github.io/agentmesh/known-errors/",
    label: "First-party", why: "The author of AgentMesh publishes it.",
  },
};

// A local build label ("+acme.jane") is private and no registry needs it.
const publicVersion = version => version.split("+")[0];
const readable = version => { try { parseVersion(version); return true; } catch { return false; } };

// read: parsePaste's result. facts: the same five values after the visitor's edits.
// Returns { requests, note } in the order to ask, or { why } when nothing can be sent.
export function buildRequests(read, { package: pkg, version, python, error_type, symbol }) {
  if (read.shadowed) return { why: "Your traceback points at your own file, not the library." };
  // the message stands in only when there is no symbol
  const message = symbol ? null : read.message;
  if (!error_type || !(symbol || message)) return { why: "No error type and symbol or message could be read." };
  if (!pkg) return { why: "The library is not known." };
  if (!Object.hasOwn(SITES, pkg)) return { why: "Only NumPy, pandas, seaborn and AgentMesh have known errors sites so far." };
  const site = SITES[pkg];
  if (site.proof && read.links?.[pkg] !== site.proof) return { why: "PyPI's agentmesh is someone else's package. Paste the output of \"pip show -v agentmesh\" so its Known Errors link shows which one you have." };
  if (!version) return { why: `Add the installed version of ${site.project}.` };
  if (!readable(version)) return { why: "That is not a version number." };
  if (!/^\w{1,100}$/.test(error_type) || (symbol && !(symbol.length <= 100 && site.symbol.test(symbol))) || (python && !/^\d(\.\d{1,3}){1,2}$/.test(python))) {
    return { why: "Check the error type, symbol and Python version." };
  }
  const minor = python && python.split(".").slice(0, 2).join(".");
  const make = (name, installed, other) => Object.freeze({ schema: "known-errors-request/0.1", package: name, version: publicVersion(installed),
    ...(minor && { python: minor }), error_type, ...(symbol ? { symbol } : { message }),
    ...(other && { dependencies: Object.freeze({ [other[0]]: publicVersion(other[1]) }) }) });

  // two libraries: only the one that called, never the pip list
  const caller = read.caller ? packageName(read.caller) : null;
  const hasSite = caller !== null && Object.hasOwn(SITES, caller) && SITES[caller].asCaller;
  // the visitor may name the caller as the library; then the one that raised is the other library
  const other = pkg === caller ? read.package : caller;
  const named = other && other !== pkg && DEPENDENCY_NAMES.includes(other) && read.versions[other] ? other : null;
  // a caller with its own site hears about both libraries there, so the owner is not told about it
  const ownerDependency = hasSite && caller !== pkg ? null : named;
  const requests = [make(pkg, version, ownerDependency && [ownerDependency, read.versions[ownerDependency]])];
  let note = "";
  if (hasSite && caller !== pkg && symbol && SITES[caller].symbol.test(symbol)) {
    if (read.versions[caller]) requests.push(make(caller, read.versions[caller], DEPENDENCY_NAMES.includes(pkg) ? [pkg, version] : null));
    else note = `Add ${caller}'s version to the pip output to ask its site too.`;
  }
  return { requests, note };
}
