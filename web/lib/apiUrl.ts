/** Join a base and path. "/" or "" becomes a same-origin path, never //captures/... */
export function joinApiUrl(base: string, path: string): string {
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const cleanBase = base.replace(/\/+$/, "");
  return cleanBase ? `${cleanBase}${cleanPath}` : cleanPath;
}
