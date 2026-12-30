// Reads a pasted traceback and pip output in the browser. The paste is only read, never run or sent.
import { parseVersion } from "./versions.js";

const MAX_TEXT = 200_000;
const MAX_LINE = 2000;
const IMPORT_TO_PACKAGE = { sklearn: "scikit-learn", cv2: "opencv-python", PIL: "pillow", yaml: "pyyaml", bs4: "beautifulsoup4" };
const STDLIB = new Set(("abc argparse array ast asyncio base64 builtins collections contextlib copy csv dataclasses datetime decimal enum "
  + "functools glob hashlib heapq importlib inspect io itertools json logging math multiprocessing operator os pathlib pickle "
  + "random re shutil socket sqlite3 statistics string subprocess sys tempfile threading time types typing unittest urllib uuid zipfile").split(" "));
// Libraries that share a class name. A class name alone never picks one.
const CLASS_OWNERS = { DataFrame: ["pandas", "polars"], Series: ["pandas", "polars"], NDFrame: ["pandas"], ndarray: ["numpy"] };

// quotes around the whole message only; 'DataFrame' object ... 'append' starts and ends with one too
const unquote = text => text.replace(/^(["'])((?:(?!\1).)*)\1$/, "$2");

const lines = text => String(text ?? "").slice(0, MAX_TEXT)
  .replace(/\x1b\[[0-9;]*[A-Za-z]/g, "").split(/\r\n|\r|\n/).map(line => line.slice(0, MAX_LINE));

export const normalizeName = name => name.toLowerCase().replace(/[-_.]+/g, "-");

// A quoted text, apostrophes inside words allowed; one that never closes runs to the end of the line.
const QUOTED = /(?<!\w)([rbfu]{0,2})(["'`])(?:((?:(?!\2).|\2(?=\w))*)\2(?!\w)|.*$)/gi;
// A quoted name stays only where Python or a library quotes its own names, so registries can match on it.
const NAMED_BEFORE = /(?:\bmodule|\bmodule named|\battribute|\bimport name|import name '[\w.]+' from|\bargument|\bkeys\(s\):|\bDid you mean:) $/i;
const NAMED_AFTER = /^ (?:object\b|is no longer supported\b)/;

const maskQuoted = (all, prefix, quote, inner, at, text) => inner !== undefined && /^[A-Za-z_][\w.]{0,60}$/.test(inner)
  && (NAMED_BEFORE.test(text.slice(0, at)) || NAMED_AFTER.test(text.slice(at + all.length))) ? all : `${prefix}<value>`;

// The one cleaning used both for a message that is sent and for the text a registry matches on.
// It masks by pattern, so it can miss things: the consent card still shows the result first.
export function cleanMessage(text) {
  return String(text ?? "").split(/\r\n|\r|\n/)[0].slice(0, MAX_LINE)
    // a closing quote stays, so the quoted rule below still sees where the name ends
    .replace(/\b[a-z][a-z0-9+.-]{1,20}:\/\/\S*[^\s'"]/gi, "<link>")
    .replace(/[\p{L}\p{M}\p{N}_.+-]{1,64}@[\p{L}\p{M}\p{N}_-]{1,63}(\.[\p{L}\p{M}\p{N}_-]{1,63}){1,8}/gu, "<email>")
    .replace(/\b(?:www\.[\w-]+\.\S+|(?:[\w-]{1,63}\.){1,8}(?:com|org|net|io|dev|app|ai|co|in|uk|edu|gov)(?::\d+)?[/?#]\S*)/gi, "<link>")
    .replace(QUOTED, maskQuoted)
    .replace(/\b(?:sk-|sk_(?:live|test)_|rk_live_|gh[pousr]_|github_pat_|glpat-|xox[abprs]-|AIza)[\w-]{6,}|\bhf_[A-Za-z0-9]{20,}|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b/g, "<secret>")
    // a path can hold spaces and a person's name, so everything after its start goes.
    // Runs before the two rules below, which stop at the first space
    .replace(/[^\s"'`()<>=]*(?:[\w.~%$}:*-][\\/]|[\\/][\w.~%$*\\]).*$/, "<path>")
    .replace(/((?:password|passwd|pwd|secret|token|api[_-]?key|authorization|credential)s?\s*:\s*)(?:(?:Bearer|Basic|Token)\s+)?(?!<)\S+/gi, "$1<secret>")
    .replace(/([\w-]{1,64}\s*=)(?!=)\s*(?!<)\S+/g, "$1<value>")
    .replace(/\b(?=[A-Za-z_-]{0,200}\d)[A-Za-z0-9_-]{24,}\b/g, "<secret>")
    .replace(/\s+/g, " ").trim().slice(0, 200);
}

// An import or folder name as the name pip knows it.
export const packageName = name => normalizeName(IMPORT_TO_PACKAGE[name] ?? name);

export function parsePip(text) {
  const found = new Map();
  let python = null, name = null, project = null;
  const links = {};
  const add = (rawName, version) => {
    const key = normalizeName(rawName);
    if (version !== null) { try { parseVersion(version); } catch { version = null; } }
    const set = found.get(key) ?? new Set();
    if (version !== null) set.add(version);
    found.set(key, set);
  };
  for (const raw of lines(text)) {
    const line = raw.trim();
    let m;
    if ((m = /^Python (\d+\.\d+(?:\.\d+)?)/.exec(line))) python = m[1];
    else if ((m = /^Name:\s*([\w.-]+)$/.exec(line))) name = project = m[1];
    // "pip show -v" lists it under Project-URLs; it tells two packages with one name apart
    else if (project && (m = /^Known Errors,\s*(https:\/\/\S+)$/.exec(line))) links[normalizeName(project)] = m[1];
    else if (name && (m = /^Version:\s*(\S+)$/.exec(line))) { add(name, m[1]); name = null; }
    else if ((m = /^([A-Za-z0-9][\w.-]*)\s*==\s*([^\s;#]+)/.exec(line))) add(m[1], m[2]);
    // a Git or file install has a link, not a version
    else if ((m = /^([A-Za-z0-9][\w.-]*)\s+@\s+\S/.exec(line))) add(m[1], null);
    else if ((m = /^([A-Za-z0-9][\w.-]*)\s+(\d[\w.!+-]*)(\s+\S.*)?$/.exec(line))) add(m[1], m[2]);
  }
  const versions = {}, conflicts = [];
  for (const [key, set] of found) {
    if (set.size === 1) versions[key] = [...set][0];
    else if (set.size > 1) conflicts.push(key);
  }
  return { versions, conflicts, python, links };
}

const EXCEPTION = /^((?:[A-Za-z_]\w*\.){0,6}[A-Za-z_]\w*(?:Error|Exception|Warning))(?::\s?(.*))?$/;
const HEADER = /Traceback \(most recent call last\)/;

function parseFrame(line) {
  const m = /^\s*File "([^"]+)", line \d+/.exec(line) ?? /^\s*File (.+?):\d+(?:, in .*)?$/.exec(line);
  const path = m?.[1].replaceAll("\\", "/") ?? (/^\s*Cell In\[\d*\]/.test(line) ? "notebook" : null);
  if (path === null) return null;
  return { path, library: /(?:site|dist)-packages\/([A-Za-z0-9_]+)/.exec(path)?.[1] ?? null };
}

// Returns { symbol, module } for the common messages. module is null when only a class or option is named.
function readSymbol(message) {
  let m;
  if ((m = /module '([\w.]{1,100})' has no attribute '(\w{1,100})'/.exec(message))) return { symbol: `${m[1]}.${m[2]}`, module: m[1] };
  if ((m = /cannot import name '(\w{1,100})' from (?:partially initialized module )?'([\w.]{1,100})'/.exec(message))) return { symbol: `${m[2]}.${m[1]}`, module: m[2] };
  if ((m = /No module named '([\w.]{1,100})'/.exec(message))) return { symbol: m[1], module: m[1] };
  if ((m = /No such keys\(s\): '([\w.]{1,100})'/.exec(message))) return { symbol: m[1], module: null };
  if ((m = /Invalid frequency: (\w{1,20})/.exec(message))) return { symbol: `freq=${m[1]}`, module: null };
  if ((m = /^([\w.]{1,100})\(\) got an unexpected keyword argument '(\w{1,100})'/.exec(message))) return { symbol: `${m[1]}(${m[2]})`, module: null, className: m[1].split(".")[0] };
  if ((m = /'(\w{1,100})' object has no attribute '(\w{1,100})'/.exec(message))) return { symbol: `${m[1]}.${m[2]}`, module: null, className: m[1] };
  return { symbol: null, module: null };
}

export function parsePaste(traceback, pip) {
  const all = lines(traceback);
  const headers = all.flatMap((line, i) => (HEADER.test(line) ? [i] : []));
  const start = headers.at(-1) ?? -1;
  const after = all.slice(start + 1);
  // with a header, the first exception line after it; without one, the last in the paste
  let at = start < 0 ? after.findLastIndex(line => EXCEPTION.test(line)) : after.findIndex(line => EXCEPTION.test(line));
  const exception = at < 0 ? null : EXCEPTION.exec(after[at]);
  const earlier = all.slice(0, start + 1).filter(line => EXCEPTION.test(line));

  const { versions, conflicts, python: pipPython, links } = parsePip(pip);
  const frames = after.slice(0, at < 0 ? after.length : at).map(parseFrame).filter(Boolean);
  const paths = frames.map(f => f.path).join("\n");
  const fromPath = /(?:python|cpython-)(\d)\.(\d{1,2})/.exec(paths) ?? /Python(3)(\d{1,2})\//.exec(paths);
  const out = {
    error_type: exception?.[1].split(".").pop() ?? null,
    // the whole exception text, for the rules below; only a cleaned first line may ever be sent
    message: exception?.[2] ? cleanMessage(/(?<!\w)(["']).+?\1(?!\w)/.test(unquote(exception[2])) ? unquote(exception[2]) : exception[2]) : null,
    symbol: null, package: null, version: null,
    python: fromPath ? `${fromPath[1]}.${fromPath[2]}` : pipPython,
    caller: null, candidates: [], earlier, versions, conflicts, links, shadowed: false,
  };
  if (!exception) return out;

  const raw = unquote(exception[2] ?? "");
  const { symbol, module, className } = readSymbol(raw);
  out.symbol = symbol;
  const root = module?.split(".")[0];
  const libraryFrames = frames.filter(f => f.library).map(f => f.library);

  if (root) {
    const importPath = /from '[\w.]+' \(([^)]*)\)/.exec(raw)?.[1].replaceAll("\\", "/");
    // a local file or folder with the library's name hides the library
    out.shadowed = /consider renaming|partially initialized module/.test(raw)
      || frames.some(f => !f.library && f.path.split("/").pop() === `${root}.py`)
      || (!!importPath && !/(site|dist)-packages|<path>|\.\.\./.test(importPath));
    if (!out.shadowed && !STDLIB.has(root)) out.package = packageName(root);
  } else if (symbol) {
    // a class or option name needs a library line to support it
    const inner = libraryFrames.at(-1);
    const owners = CLASS_OWNERS[className];
    if (inner && (!owners || owners.includes(inner))) out.package = packageName(inner);
    else out.candidates = owners ?? [];
  }
  // AgentMesh's usage errors have no symbol, so its own exception class is what names it
  if (!out.package && exception[1].startsWith("agentmesh.")) out.package = "agentmesh";
  // Python's own modules are neither the owner nor the caller
  const outside = frames.filter(f => (f.library ? normalizeName(f.library) !== out.package : !/\/(lib|lib\/python\d\.\d+)\/[^:]*$/i.test(f.path))).at(-1);
  out.caller = outside ? outside.library ?? "your code" : null;
  out.version = out.package ? versions[out.package] ?? null : null;
  return out;
}
