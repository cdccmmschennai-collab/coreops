import assert from "node:assert/strict";
import { test } from "node:test";

import { fitWithin, pictureProblem, uploadName } from "./artwork-file.ts";

const MB = 1024 * 1024;

test("the four supported picture types are accepted up to 1 MB", () => {
  for (const type of ["image/png", "image/jpeg", "image/webp", "image/gif"]) {
    assert.equal(pictureProblem(type, MB), null, type);
  }
});

test("other files are refused", () => {
  for (const type of ["application/pdf", "image/svg+xml", "text/html", ""]) {
    assert.match(pictureProblem(type, 10) ?? "", /PNG, JPG, WebP or GIF/, type);
  }
});

test("a file over 1 MB is refused and its size is never rounded down to 1 MB", () => {
  assert.match(pictureProblem("image/gif", MB + 1) ?? "", /is 1\.1 MB/);
  assert.match(pictureProblem("image/gif", 3 * MB) ?? "", /is 3 MB/);
});

test("the upload name follows the real type, not the original file name", () => {
  assert.equal(uploadName("image/jpeg"), "picture.jpg");
  assert.equal(uploadName("image/gif"), "picture.gif");
});

test("a picture is shrunk to fit, keeps its shape and is never enlarged", () => {
  assert.deepEqual(fitWithin(4000, 3000, 1200), { width: 1200, height: 900 });
  assert.deepEqual(fitWithin(300, 200, 1200), { width: 300, height: 200 });
  assert.deepEqual(fitWithin(5000, 1, 1200), { width: 1200, height: 1 });
});
