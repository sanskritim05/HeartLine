import { describe, expect, it } from "vitest";
import {
  EMERGENCY,
  answerTwiml,
  askTwiml,
  closingTwiml,
  greetingTwiml,
  nextAfter,
  readingTwiml,
  unknownCallerTwiml,
} from "../lib/twiml";

const BASE = "https://hl.example";
const ID = "call-123";

describe("call flow TwiML", () => {
  it("greets by first name, mentions 911, and goes to Q1", () => {
    const x = greetingTwiml(BASE, ID, "Maria");
    expect(x).toContain("Hello Maria.");
    expect(x).toContain("9 1 1");
    expect(x).toContain(`${BASE}/api/twilio/voice/ask?callId=${ID}&amp;q=0&amp;attempt=1`);
  });

  it("asks a question with a single-digit DTMF gather, 8s timeout", () => {
    const x = askTwiml(BASE, ID, 0, 1);
    expect(x).toMatch(/<Gather[^>]*input="dtmf"/);
    expect(x).toMatch(/numDigits="1"/);
    expect(x).toMatch(/timeout="8"/);
    expect(x).toContain("more short of breath");
    expect(x).toContain("Press 1 for yes. Press 2 for no. Press 3 if you are not sure.");
    // no input on first attempt -> repeat once
    expect(x).toContain("q=0&amp;attempt=2");
  });

  it("moves on after the second attempt with no input", () => {
    const x = askTwiml(BASE, ID, 1, 2);
    expect(x).toContain("ask?callId=call-123&amp;q=2&amp;attempt=1");
  });

  it("goes to the reading task after Q3", () => {
    expect(nextAfter(ID, 2)).toBe(`/api/twilio/voice/reading?callId=${ID}`);
    const x = answerTwiml(BASE, ID, 2, 1, true);
    expect(x).toContain("/api/twilio/voice/reading?callId=call-123");
  });

  it("re-asks on an invalid key", () => {
    const x = answerTwiml(BASE, ID, 0, 1, false);
    expect(x).toContain("Sorry, please press 1, 2, or 3.");
    expect(x).toContain("q=0&amp;attempt=2");
  });

  it("records the reading with beep, 15s max, no trimming, status callback", () => {
    const x = readingTwiml(BASE, ID);
    expect(x).toContain("Today is a good day to take a walk outside with my family.");
    expect(x).toMatch(/<Record[^>]*maxLength="15"/);
    expect(x).toMatch(/playBeep="true"/);
    expect(x).toMatch(/trim="do-not-trim"/);
    expect(x).toContain(`recordingStatusCallback="${BASE}/api/twilio/recording?callId=${ID}"`);
    expect(x).toContain(`${BASE}/api/twilio/voice/done?callId=${ID}`);
  });

  it("closing always includes the emergency line and hangs up", () => {
    const x = closingTwiml("Maria");
    expect(x).toContain("A nurse may call you");
    expect(x).toContain("9 1 1");
    expect(x).toContain("<Hangup/>");
    expect(EMERGENCY).toContain("hang up and call");
  });

  it("unknown inbound callers get a polite message", () => {
    const x = unknownCallerTwiml();
    expect(x).toContain("could not find your phone number");
    expect(x).toContain("<Hangup/>");
  });

  it("uses slow speech", () => {
    expect(greetingTwiml(BASE, ID, "A")).toContain('<prosody rate="90%">');
  });
});
