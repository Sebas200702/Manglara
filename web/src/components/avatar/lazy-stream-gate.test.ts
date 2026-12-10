import { describe, expect, test } from "bun:test";
import { LazyStreamGate } from "./lazy-stream-gate";

const tick = () => new Promise((r) => setTimeout(r, 0));

function setup() {
  let starts = 0;
  let release: () => void = () => {};
  const delivered: number[] = [];
  const gate = new LazyStreamGate<number>(
    () => {
      starts++;
      return new Promise<void>((resolve) => { release = resolve; });
    },
    (n) => delivered.push(n),
  );
  return { gate, delivered, release: () => release(), starts: () => starts };
}

describe("LazyStreamGate", () => {
  test("an active gate with no audio never starts the stream", async () => {
    const t = setup();
    t.gate.activate();
    await tick();
    expect(t.starts()).toBe(0);
  });

  test("first item starts once, queues, and flushes in order when ready", async () => {
    const t = setup();
    t.gate.activate();
    t.gate.push(1);
    t.gate.push(2);
    expect(t.starts()).toBe(1);
    expect(t.delivered).toEqual([]);
    t.release();
    await tick();
    expect(t.delivered).toEqual([1, 2]);
    t.gate.push(3);
    expect(t.delivered).toEqual([1, 2, 3]);
    expect(t.starts()).toBe(1);
  });

  test("ignores items while inactive", async () => {
    const t = setup();
    t.gate.push(1);
    await tick();
    expect(t.starts()).toBe(0);
    expect(t.delivered).toEqual([]);
  });

  test("deactivate during a start discards the stale start and its queue", async () => {
    const t = setup();
    t.gate.activate();
    t.gate.push(1);
    t.gate.deactivate();
    t.release();
    await tick();
    expect(t.delivered).toEqual([]);
    t.gate.push(2);
    expect(t.delivered).toEqual([]);
  });

  test("reactivating after a stale start begins a fresh start", async () => {
    const t = setup();
    t.gate.activate();
    t.gate.push(1);
    t.gate.deactivate();
    t.gate.activate();
    t.gate.push(2);
    expect(t.starts()).toBe(2);
    t.release();
    await tick();
    expect(t.delivered).toEqual([2]);
  });

  test("reset makes the next item start the stream again", async () => {
    const t = setup();
    t.gate.activate();
    t.gate.push(1);
    t.release();
    await tick();
    t.gate.reset();
    t.gate.push(2);
    expect(t.starts()).toBe(2);
  });

  test("a failed start stops retrying until reactivated", async () => {
    let starts = 0;
    const gate = new LazyStreamGate<number>(
      () => { starts++; return Promise.reject(new Error("boom")); },
      () => {},
    );
    gate.activate();
    gate.push(1);
    await tick();
    gate.push(2);
    await tick();
    expect(starts).toBe(1);
    gate.deactivate();
    gate.activate();
    gate.push(3);
    expect(starts).toBe(2);
  });

  test("caps the pending queue", async () => {
    const delivered: number[] = [];
    let release: () => void = () => {};
    const gate = new LazyStreamGate<number>(
      () => new Promise<void>((r) => { release = r; }),
      (n) => delivered.push(n),
      3,
    );
    gate.activate();
    for (let i = 1; i <= 5; i++) gate.push(i);
    release();
    await tick();
    expect(delivered).toEqual([3, 4, 5]);
  });
});
