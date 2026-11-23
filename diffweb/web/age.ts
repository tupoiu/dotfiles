// A compact age: 45s, 3m, 5h, 2d, 6w, 1y. The same steps as forge.relative_age.
export function age(seconds: number): string {
  seconds = Math.max(0, seconds);
  const steps: [limit: number, divisor: number, suffix: string][] = [
    [60, 1, "s"],
    [3600, 60, "m"],
    [86400, 3600, "h"],
    [7 * 86400, 86400, "d"],
    [365 * 86400, 7 * 86400, "w"],
  ];
  for (const [limit, divisor, suffix] of steps) {
    if (seconds < limit) return `${Math.floor(seconds / divisor)}${suffix}`;
  }
  return `${Math.floor(seconds / (365 * 86400))}y`;
}

// How long ago a unix time was, e.g. "3d ago".
export const ago = (at: number): string => `${age(Date.now() / 1000 - at)} ago`;
