/**
 * All tabs share one stored session. When another tab signs in, signs out or clears storage, this tab
 * still shows the old account, so it must load again before it sends anything.
 */
export function otherTabAction(mine: string | null, stored: string | null): "stay" | "reload" | "start" {
  if (mine === stored) return "stay";
  return stored ? "reload" : "start";
}
