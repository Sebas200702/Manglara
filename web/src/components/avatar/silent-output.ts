/** The slice of TalkingHead's audio graph that decides what reaches the speakers. */
export interface AvatarOutputNodes {
  audioStreamGainNode: { disconnect(destination: unknown): void };
  audioSpeechGainNode: { disconnect(destination: unknown): void };
  audioReverbNode: unknown;
}

/**
 * Cuts the avatar's graph off from the speakers while its analyser and HeadAudio taps keep running.
 *
 * TalkingHead reaches the reverb (and so the destination) by two routes: stream gain -> reverb, and
 * playback worklet -> analyser -> speech gain -> reverb. Cutting only the first leaves the avatar playing its
 * copy of the voice through the second, a few tens of milliseconds off the direct playback: the listener hears
 * two voices at once. Both routes must go.
 */
export function silenceAvatarOutput(head: AvatarOutputNodes): void {
  for (const gain of [head.audioStreamGainNode, head.audioSpeechGainNode]) {
    try {
      gain.disconnect(head.audioReverbNode);
    } catch {
      // already disconnected
    }
  }
}
