export function samplesAllowed(input: { demo: boolean; token: string | null; mock: boolean }): boolean {
  return Boolean(input.token) && input.demo && !input.mock;
}
