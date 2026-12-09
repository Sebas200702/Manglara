/** Minimal AudioContext surface the guard needs (keeps it testable without WebAudio). */
export interface GuardableContext {
  state: string;
  resume(): Promise<void>;
  suspend(): Promise<void>;
}

const GUARDED = Symbol.for("manglara.audioContextGuarded");

/**
 * Make `resume()`/`suspend()` safe on a context that may be closed at any moment.
 *
 * TalkingHead calls both without awaiting them and recreates its context when the
 * stream sample rate differs, so a pending call on the discarded context rejects
 * with "AudioContext is closed" as an unhandled rejection. A closed context has
 * nothing left to resume or suspend, so those calls become no-ops. Idempotent.
 */
export function guardAudioContext<T extends GuardableContext>(ctx: T): T {
  const marked = ctx as T & { [GUARDED]?: boolean };
  if (marked[GUARDED]) return ctx;
  marked[GUARDED] = true;
  for (const method of ["resume", "suspend"] as const) {
    const original = ctx[method].bind(ctx);
    ctx[method] = () => {
      if (ctx.state === "closed") return Promise.resolve();
      try {
        return Promise.resolve(original()).catch(() => undefined);
      } catch {
        return Promise.resolve();
      }
    };
  }
  return ctx;
}

/** True when the context can still be used. */
export function isContextUsable(ctx: { state: string } | null | undefined): boolean {
  return Boolean(ctx) && ctx?.state !== "closed";
}
