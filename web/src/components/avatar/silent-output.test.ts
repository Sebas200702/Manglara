import { describe, expect, test } from "bun:test";
import { silenceAvatarOutput } from "./silent-output";

/** Minimal audio graph: connect/disconnect record edges; the real analyser is a pass-through node. */
class FakeNode {
  private readonly targets = new Set<FakeNode>();
  connect(node: FakeNode) { this.targets.add(node); }
  disconnect(node: FakeNode) {
    if (!this.targets.delete(node)) throw new Error("InvalidAccessError");
  }
  reaches(goal: FakeNode, seen = new Set<FakeNode>()): boolean {
    if (this === goal) return true;
    if (seen.has(this)) return false;
    seen.add(this);
    return [...this.targets].some((node) => node.reaches(goal, seen));
  }
}

/** Mirrors TalkingHead.initAudioGraph and streamStart wiring. */
function talkingHeadGraph() {
  const g = {
    worklet: new FakeNode(),
    audioStreamGainNode: new FakeNode(),
    audioAnalyzerNode: new FakeNode(),
    audioSpeechGainNode: new FakeNode(),
    audioReverbNode: new FakeNode(),
    destination: new FakeNode(),
    headAudioTap: new FakeNode(),
  };
  g.audioAnalyzerNode.connect(g.audioSpeechGainNode);
  g.audioSpeechGainNode.connect(g.audioReverbNode);
  g.audioStreamGainNode.connect(g.audioReverbNode);
  g.audioReverbNode.connect(g.destination);
  g.worklet.connect(g.audioStreamGainNode);
  g.worklet.connect(g.audioAnalyzerNode);
  g.audioStreamGainNode.connect(g.headAudioTap);
  return g;
}

describe("silenceAvatarOutput", () => {
  test("nothing the playback worklet emits reaches the destination, by any route", () => {
    const g = talkingHeadGraph();
    expect(g.worklet.reaches(g.destination)).toBe(true);
    silenceAvatarOutput(g);
    expect(g.worklet.reaches(g.destination)).toBe(false);
  });

  test("the analyser and the HeadAudio tap stay fed", () => {
    const g = talkingHeadGraph();
    silenceAvatarOutput(g);
    expect(g.worklet.reaches(g.audioAnalyzerNode)).toBe(true);
    expect(g.worklet.reaches(g.headAudioTap)).toBe(true);
  });

  test("is idempotent and tolerates routes already cut", () => {
    const g = talkingHeadGraph();
    silenceAvatarOutput(g);
    expect(() => silenceAvatarOutput(g)).not.toThrow();
    expect(g.worklet.reaches(g.destination)).toBe(false);
  });
});
