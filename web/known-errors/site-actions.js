import { matchErrorAction } from "./core/match-action.js";

export function registerActions(actions) {
  actions.register(matchErrorAction());
}
