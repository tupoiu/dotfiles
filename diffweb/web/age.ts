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

// An age to two units, the second dropped when it is zero: 4m 30s, 5h 20m,
// 1d 6h, 2w 3d, 1y 4w. Under a minute it is just seconds.
export function age2(seconds: number): string {
  let left = Math.floor(Math.max(0, seconds));
  const units: [size: number, suffix: string][] = [
    [365 * 86400, "y"],
    [7 * 86400, "w"],
    [86400, "d"],
    [3600, "h"],
    [60, "m"],
    [1, "s"],
  ];
  const i = units.findIndex(([size]) => left >= size);
  if (i < 0 || i === units.length - 1) return `${left}s`;
  const [size, suffix] = units[i]!;
  const big = Math.floor(left / size);
  left -= big * size;
  const [nextSize, nextSuffix] = units[i + 1]!;
  const small = Math.floor(left / nextSize);
  return small ? `${big}${suffix} ${small}${nextSuffix}` : `${big}${suffix}`;
}

// How long ago a unix time was, e.g. "3d ago".
export const ago = (at: number): string => `${age(Date.now() / 1000 - at)} ago`;
