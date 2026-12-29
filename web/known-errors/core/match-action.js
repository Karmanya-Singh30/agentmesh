// A library site's match_error action, registered by its page and by its bridge.
import { DEPENDENCY_NAMES, REQUEST_KEYS, matchRegistry } from "./known-errors.js";
import { parseVersion } from "./versions.js";

const registryUrl = new URL("../known-errors.json", import.meta.url);

const text = maxLength => ({ type: "string", maxLength });
const dependencies = {
  type: "object",
  properties: Object.fromEntries(DEPENDENCY_NAMES.map(name => [name, text(100)])),
  additionalProperties: false,
};

export function matchErrorAction(extra = {}) {
  return {
    name: "match_error",
    description: "Look up a published fix on this site. Takes the library, its installed version, the error type and the symbol, such as numpy, 2.6.0, AttributeError, numpy.trapz, plus dependencies when the request names another library. Returns a result (match, no_match, other_version and so on) and, for a match, the entries with fixes and sources. Changes nothing.",
    effect: "read",
    inputSchema: {
      type: "object",
      properties: Object.fromEntries(REQUEST_KEYS.map(key => [key, key === "dependencies" ? dependencies : text(key === "message" ? 200 : 100)])),
      required: ["package", "error_type"],
      additionalProperties: false,
    },
    async execute(request) {
      const versions = Object.values(request.dependencies ?? {});
      if (versions.length > 1) throw new Error("Send at most one library in dependencies.");
      try { versions.forEach(parseVersion); } catch { throw new Error("The dependencies value is not a version number."); }
      const answer = (result, entries = []) => ({ schema: "known-errors-reply/0.1", package: request.package, request, result, entries });
      let response;
      try {
        response = await fetch(registryUrl, { credentials: "omit", redirect: "error" });
      } catch {
        return answer("registry_unavailable");
      }
      if (!response.ok) return answer("registry_unavailable");
      // The publisher checks the whole file before publishing (core/format.js). Here, a file
      // that cannot be read is reported as that, never as "no match".
      try {
        const registry = await response.json();
        if (registry.schema !== "known-errors/0.1") return answer("registry_invalid");
        const { result, entries } = matchRegistry(registry, request);
        return answer(result, entries);
      } catch {
        return answer("registry_invalid");
      }
    },
    ...extra,
  };
}
