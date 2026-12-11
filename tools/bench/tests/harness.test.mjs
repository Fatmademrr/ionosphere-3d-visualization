import assert from 'node:assert/strict';
import { test } from 'node:test';
import { cameraPath, runBenchmark, summarize } from '../harness.js';

test('camera path makes exactly one full orbit', () => {
  assert.equal(cameraPath(0, 600).azimuthDeg, 0);
  assert.equal(cameraPath(300, 600).azimuthDeg, 180);
  assert.equal(cameraPath(600, 600).azimuthDeg, 0);
  assert.equal(cameraPath(10, 600).elevationDeg, 20);
});

test('summarize returns order statistics', () => {
  const s = summarize([1, 2, 3, 4, 100]);
  assert.equal(s.median, 3);
  assert.equal(s.min, 1);
  assert.equal(s.max, 100);
  assert.equal(s.mean, 22);
});

test('runBenchmark measures fps and time to first image with an injected clock', async () => {
  let t = 1000;
  const cameras = [];
  const result = await runBenchmark({
    label: 'fake',
    frames: 20,
    warmupFrames: 5,
    startTime: 400,
    now: () => t,
    nextFrame: async () => { t += 16; }, // 16 ms between frames
    setCamera: (c) => cameras.push(c),
    renderFrame: () => { t += 4; },        // 4 ms of rendering
    finishFrame: async () => { t += 2; },  // 2 ms GPU wait
  });
  assert.equal(result.label, 'fake');
  assert.equal(result.timeToFirstImageMs, 1006 - 400);
  assert.equal(result.frames, 20);
  assert.ok(Math.abs(result.fpsMean - 1000 / 22) < 1e-9);
  assert.equal(result.renderMs.median, 6);
  assert.equal(cameras.length, 1 + 5 + 20);
  assert.equal(result.schemaVersion, 1);
});
