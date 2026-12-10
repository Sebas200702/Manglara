const SAMPLE_RATE = 24000;

/**
 * Jitter buffer: when playback starts (or restarts after running dry) the first chunk is scheduled this far
 * ahead of the clock, so chunks that arrive a little late do not leave audible gaps.
 */
export const PLAYBACK_LEAD_SECONDS = 0.15;

function base64ToPcm16(base64: string): Int16Array {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Int16Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 2);
}

function pcm16ToFloat32(pcm16: Int16Array): Float32Array {
  const float32 = new Float32Array(pcm16.length);
  for (let i = 0; i < pcm16.length; i++) {
    float32[i] = pcm16[i] / 32768;
  }
  return float32;
}

export class AudioPlaybackQueue {
  private nextStartTime = 0;
  private activeSources = new Set<AudioBufferSourceNode>();
  private _isPlaying = false;
  private onSpeaking: ((speaking: boolean) => void) | undefined;

  constructor(private ctx: AudioContext) {}

  get isPlaying(): boolean {
    return this._isPlaying;
  }

  /** Schedules a chunk and returns how many seconds from now it starts playing (0 when empty). */
  enqueue(base64Pcm: string, onSpeakingChange?: (speaking: boolean) => void): number {
    const pcm16 = base64ToPcm16(base64Pcm);
    if (pcm16.length === 0) return 0;

    const float32 = pcm16ToFloat32(pcm16);
    const buffer = this.ctx.createBuffer(1, float32.length, SAMPLE_RATE);
    buffer.getChannelData(0).set(float32);

    const source = this.ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.ctx.destination);

    const now = this.ctx.currentTime;
    if (this.nextStartTime < now) {
      this.nextStartTime = now + PLAYBACK_LEAD_SECONDS;
    }
    const startsIn = this.nextStartTime - now;

    this.onSpeaking = onSpeakingChange ?? this.onSpeaking;
    const wasPlaying = this._isPlaying;
    this._isPlaying = true;
    if (!wasPlaying) onSpeakingChange?.(true);

    source.start(this.nextStartTime);
    this.nextStartTime += buffer.duration;

    this.activeSources.add(source);
    source.onended = () => {
      this.activeSources.delete(source);
      if (this.activeSources.size === 0) {
        this._isPlaying = false;
        onSpeakingChange?.(false);
      }
    };
    return startsIn;
  }

  /** Flushes everything scheduled; reports speaking=false right away if audio was queued or playing. */
  stop(): void {
    const wasPlaying = this._isPlaying;
    for (const source of this.activeSources) {
      // A flushed source's late `ended` event must not touch the state of a later playback.
      source.onended = null;
      try {
        source.stop();
      } catch {
        // already stopped
      }
    }
    this.activeSources.clear();
    this.nextStartTime = 0;
    this._isPlaying = false;
    if (wasPlaying) this.onSpeaking?.(false);
  }
}
