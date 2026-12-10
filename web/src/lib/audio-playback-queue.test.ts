import { describe, expect, test } from "bun:test";
import { AudioPlaybackQueue, PLAYBACK_LEAD_SECONDS } from "./audio-playback-queue";

const pcm = (samples: number) =>
  btoa(String.fromCharCode(...new Uint8Array(new Int16Array(samples).buffer)));

const fakeContext = () => {
  const starts: number[] = [];
  const ctx = {
    currentTime: 10,
    createBuffer: (_c: number, length: number, rate: number) => ({
      duration: length / rate,
      getChannelData: () => new Float32Array(length),
    }),
    createBufferSource: () => ({
      connect() {},
      start: (at: number) => starts.push(at),
      stop() {},
      onended: null as (() => void) | null,
      buffer: null,
    }),
    destination: {},
  };
  return { ctx: ctx as unknown as AudioContext, starts, advance: (s: number) => (ctx.currentTime += s) };
};

describe("AudioPlaybackQueue jitter buffer", () => {
  test("first chunk starts a lead after now and the next chunk is contiguous", () => {
    const { ctx, starts } = fakeContext();
    const queue = new AudioPlaybackQueue(ctx);
    const delay = queue.enqueue(pcm(2400)); // 100 ms
    queue.enqueue(pcm(2400));
    expect(delay).toBeCloseTo(PLAYBACK_LEAD_SECONDS, 5);
    expect(starts[0]).toBeCloseTo(10 + PLAYBACK_LEAD_SECONDS, 5);
    expect(starts[1]).toBeCloseTo(starts[0] + 0.1, 5);
  });

  test("a chunk that arrives after the queue ran dry rebuffers with a new lead", () => {
    const { ctx, starts, advance } = fakeContext();
    const queue = new AudioPlaybackQueue(ctx);
    queue.enqueue(pcm(2400));
    advance(2);
    const delay = queue.enqueue(pcm(2400));
    expect(delay).toBeCloseTo(PLAYBACK_LEAD_SECONDS, 5);
    expect(starts[1]).toBeCloseTo(12 + PLAYBACK_LEAD_SECONDS, 5);
  });

  test("empty chunk schedules nothing", () => {
    const { ctx, starts } = fakeContext();
    expect(new AudioPlaybackQueue(ctx).enqueue("")).toBe(0);
    expect(starts).toHaveLength(0);
  });
});

describe("AudioPlaybackQueue stop", () => {
  test("flushes scheduled sources and reports speaking=false immediately", () => {
    const stopped: boolean[] = [];
    const ctx = {
      currentTime: 0,
      createBuffer: (_c: number, length: number, rate: number) => ({ duration: length / rate, getChannelData: () => new Float32Array(length) }),
      createBufferSource: () => ({ connect() {}, start() {}, stop: () => stopped.push(true), onended: (() => {}) as (() => void) | null, buffer: null }),
      destination: {},
    } as unknown as AudioContext;
    const queue = new AudioPlaybackQueue(ctx);
    const speaking: boolean[] = [];
    queue.enqueue(pcm(2400), (s) => speaking.push(s));
    queue.enqueue(pcm(2400), (s) => speaking.push(s));
    queue.stop();
    expect(stopped.length).toBe(2);
    expect(queue.isPlaying).toBe(false);
    expect(speaking).toEqual([true, false]);
    queue.stop();
    expect(speaking).toEqual([true, false]);
  });

  test("a flushed source's late ended event does not disturb later playback", () => {
    const sources: { onended: (() => void) | null }[] = [];
    const ctx = {
      currentTime: 0,
      createBuffer: (_c: number, length: number, rate: number) => ({ duration: length / rate, getChannelData: () => new Float32Array(length) }),
      createBufferSource: () => { const s = { connect() {}, start() {}, stop() {}, onended: null as (() => void) | null, buffer: null }; sources.push(s); return s; },
      destination: {},
    } as unknown as AudioContext;
    const queue = new AudioPlaybackQueue(ctx);
    const speaking: boolean[] = [];
    queue.enqueue(pcm(2400), (s) => speaking.push(s));
    queue.stop();
    queue.enqueue(pcm(2400), (s) => speaking.push(s));
    expect(sources[0].onended).toBeNull();
    expect(queue.isPlaying).toBe(true);
    expect(speaking).toEqual([true, false, true]);
  });
});
