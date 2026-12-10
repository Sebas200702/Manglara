/**
 * Starts the avatar's audio analysis graph lazily, on the first item of audio/text,
 * instead of when the avatar becomes visible. Idle avatars therefore never touch the
 * AudioContext, and a deactivate while a start is in flight cannot leave a graph
 * running (a stale start is discarded by generation).
 */
export class LazyStreamGate<T> {
  private active = false;
  private ready = false;
  private starting = false;
  private failed = false;
  private generation = 0;
  private pending: T[] = [];

  constructor(
    private readonly start: () => Promise<void>,
    private readonly deliver: (item: T) => void,
    private readonly maxPending = 64,
  ) {}

  get isActive(): boolean {
    return this.active;
  }

  activate(): void {
    this.active = true;
    this.failed = false;
  }

  /** Drops queued items and invalidates any start still in flight. */
  deactivate(): void {
    this.active = false;
    this.ready = false;
    this.starting = false;
    this.generation++;
    this.pending = [];
  }

  /** Marks the stream as stopped by someone else; the next push starts it again. */
  reset(): void {
    this.ready = false;
    this.starting = false;
    this.generation++;
    this.pending = [];
  }

  push(item: T): void {
    if (!this.active || this.failed) return;
    if (this.ready) {
      this.deliver(item);
      return;
    }
    this.pending.push(item);
    if (this.pending.length > this.maxPending) this.pending.shift();
    this.ensureStarted();
  }

  private ensureStarted(): void {
    if (this.starting) return;
    this.starting = true;
    const generation = this.generation;
    void this.start()
      .then(() => {
        if (generation !== this.generation) return;
        this.ready = true;
        this.starting = false;
        const queued = this.pending;
        this.pending = [];
        for (const item of queued) this.deliver(item);
      })
      .catch(() => {
        if (generation !== this.generation) return;
        this.starting = false;
        this.failed = true;
        this.pending = [];
      });
  }
}
