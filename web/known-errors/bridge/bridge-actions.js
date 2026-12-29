// The one read other sites may call. It returns only what known-errors.json already publishes.
import { matchErrorAction } from "../core/match-action.js";

export function registerActions(actions) {
  actions.register(matchErrorAction({ availability: "bridge", callerOrigins: ["*"] }));
}
