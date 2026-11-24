// The two-unit ages on the PR page's commits (web/age.ts).

import { expect, test } from "bun:test";
import { age2 } from "../diffweb/web/age.ts";

const M = 60, H = 3600, D = 86400, W = 7 * D, Y = 365 * D;

test("age2 gives two units, the larger first", () => {
  expect(age2(4 * M + 30)).toBe("4m 30s");
  expect(age2(5 * H + 20 * M + 59)).toBe("5h 20m");
  expect(age2(D + 6 * H)).toBe("1d 6h");
  expect(age2(2 * W + 3 * D)).toBe("2w 3d");
  expect(age2(Y + 4 * W)).toBe("1y 4w");
});

test("age2 drops a zero second unit, and gives seconds alone under a minute", () => {
  expect(age2(3 * H)).toBe("3h");
  expect(age2(45)).toBe("45s");
  expect(age2(0)).toBe("0s");
  expect(age2(-5)).toBe("0s");
});
