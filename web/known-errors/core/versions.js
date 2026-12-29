// PEP 440 ordering and the stated subset of specifiers (>= > <= < == !=, comma-joined), following
// Python's `packaging` with prereleases=True. Anything else throws: refused, not guessed.

const PRE = { a: 0, alpha: 0, b: 1, beta: 1, c: 2, rc: 2, pre: 2, preview: 2 };
const VERSION = /^v?(?:(\d{1,9})!)?(\d{1,9}(?:\.\d{1,9}){0,9})(?:[-_.]?(alpha|a|beta|b|preview|pre|c|rc)[-_.]?(\d{0,9}))?(?:-(\d{1,9})|[-_.]?(post|rev|r)[-_.]?(\d{0,9}))?(?:[-_.]?(dev)[-_.]?(\d{0,9}))?(?:\+([a-z0-9]{1,30}(?:[-_.][a-z0-9]{1,30}){0,5}))?$/;

export function parseVersion(text) {
  const m = typeof text === "string" && text.length <= 100 && VERSION.exec(text.trim().toLowerCase());
  if (!m) throw new Error("Unsupported version.");
  const release = m[2].split(".").map(Number);
  while (release.length > 1 && release.at(-1) === 0) release.pop();
  return {
    epoch: Number(m[1] ?? 0),
    release,
    pre: m[3] ? [PRE[m[3]], Number(m[4])] : null,
    post: m[5] !== undefined ? Number(m[5]) : m[6] ? Number(m[7]) : null,
    dev: m[8] ? Number(m[9]) : null,
    local: m[10] ? m[10].split(/[-_.]/) : null,
  };
}

const compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
function compareLists(a, b, each = compare) {
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if (i >= a.length) return -1;
    if (i >= b.length) return 1;
    const order = each(a[i], b[i]);
    if (order) return order;
  }
  return 0;
}
const sameBase = (a, b) => a.epoch === b.epoch && !compareLists(a.release, b.release);
// a dev release of the final version sorts before its alphas
const preKey = v => v.pre ?? (v.post === null && v.dev !== null ? [-1, 0] : [3, 0]);
// numbers in a local label sort after words
const localPart = (a, b) => {
  const x = /^\d+$/.test(a), y = /^\d+$/.test(b);
  return x !== y ? (x ? 1 : -1) : compare(x ? Number(a) : a, y ? Number(b) : b);
};

function order(a, b) {
  return compare(a.epoch, b.epoch) || compareLists(a.release, b.release) || compareLists(preKey(a), preKey(b))
    || compare(a.post ?? -1, b.post ?? -1) || compare(a.dev ?? Infinity, b.dev ?? Infinity)
    || (a.local && b.local ? compareLists(a.local, b.local, localPart) : compare(!!a.local, !!b.local));
}

const isPre = v => v.pre !== null || v.dev !== null;

function clauseMatches(have, clause) {
  const m = /^\s*(>=|<=|==|!=|>|<)\s*(\S+)\s*$/.exec(clause);
  if (!m) throw new Error("Unsupported version range.");
  const [, op, text] = m;
  const want = parseVersion(text);
  if (want.local && op !== "==" && op !== "!=") throw new Error("Unsupported version range.");
  const open = want.local ? have : { ...have, local: null };
  const at = order(open, want);
  switch (op) {
    case "==": return at === 0;
    case "!=": return at !== 0;
    case ">=": return at >= 0;
    case "<=": return at <= 0;
    // <2.0 does not take 2.0.0rc1, and >2.5 does not take 2.5.post1 or 2.5+local
    case "<": return at < 0 && !(!isPre(want) && isPre(have) && sameBase(have, want) && (want.post === null || (have.post === want.post && !have.pre)));
    default: return order(have, want) > 0 && !(want.post === null && have.post !== null && sameBase(have, want) && !compareLists(preKey(have), preKey(want)))
      && !(have.local && order(open, want) === 0);
  }
}

export function versionMatches(version, range) {
  const have = parseVersion(version);
  return range.split(",").map(clause => clauseMatches(have, clause)).every(Boolean);
}
