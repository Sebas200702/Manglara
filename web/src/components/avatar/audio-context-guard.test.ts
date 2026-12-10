import { describe, expect, test } from "bun:test";
import { guardAudioContext, isContextUsable } from "./audio-context-guard";

function fakeContext(state = "running") {
  const calls: string[] = [];
  const ctx = {
    state,
    resume: () => (ctx.state === "closed" ? Promise.reject(new Error("AudioContext is closed.")) : (calls.push("resume"), Promise.resolve())),
    suspend: () => (ctx.state === "closed" ? Promise.reject(new Error("AudioContext is closed.")) : (calls.push("suspend"), Promise.resolve())),
  };
  return { ctx, calls };
}

describe("guardAudioContext", () => {
  test("passes calls through while the context is open", async () => {
    const { ctx, calls } = fakeContext();
    guardAudioContext(ctx);
    await ctx.resume();
    await ctx.suspend();
    expect(calls).toEqual(["resume", "suspend"]);
  });

  test("never rejects or calls into a closed context", async () => {
    const { ctx, calls } = fakeContext("closed");
    guardAudioContext(ctx);
    await expect(ctx.resume()).resolves.toBeUndefined();
    await expect(ctx.suspend()).resolves.toBeUndefined();
    expect(calls).toEqual([]);
  });

  test("swallows a rejection from a context closed mid-call", async () => {
    const { ctx } = fakeContext();
    ctx.resume = () => Promise.reject(new Error("AudioContext is closed."));
    guardAudioContext(ctx);
    await expect(ctx.resume()).resolves.toBeUndefined();
  });

  test("is idempotent", async () => {
    const { ctx, calls } = fakeContext();
    guardAudioContext(guardAudioContext(ctx));
    await ctx.resume();
    expect(calls).toEqual(["resume"]);
  });

  test("isContextUsable is false only for closed or missing contexts", () => {
    expect(isContextUsable({ state: "running" })).toBe(true);
    expect(isContextUsable({ state: "suspended" })).toBe(true);
    expect(isContextUsable({ state: "closed" })).toBe(false);
    expect(isContextUsable(null)).toBe(false);
  });
});
