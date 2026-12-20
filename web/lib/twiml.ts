/**
 * Pure TwiML builders for the HeartLine call flow (no env or DB access, unit-tested).
 *
 * Flow: greeting -> Q1 -> Q2 -> Q3 (keypad, each asked up to twice) -> reading task
 *       (<Record>) -> closing. Every call mentions 911 for emergencies.
 */
import twilio from "twilio";
import { QUESTIONS, READING_SENTENCE } from "./keypad";

const { VoiceResponse } = twilio.twiml;
type VR = InstanceType<typeof VoiceResponse>;

export const VOICE = { voice: "Polly.Joanna", language: "en-US" } as const;
export const MAX_ATTEMPTS = 2;
export const EMERGENCY = "If this is an emergency, hang up and call 9 1 1.";

/** Slow, clear speech (SSML prosody) for older listeners. */
function say(r: VR, text: string) {
  r.say(VOICE, "").prosody({ rate: "90%" }, text);
}

const qs = (o: Record<string, string | number>) =>
  "?" + Object.entries(o).map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&");

export const paths = {
  ask: (callId: string, q: number, attempt: number) => `/api/twilio/voice/ask${qs({ callId, q, attempt })}`,
  answer: (callId: string, q: number, attempt: number) => `/api/twilio/voice/answer${qs({ callId, q, attempt })}`,
  reading: (callId: string) => `/api/twilio/voice/reading${qs({ callId })}`,
  done: (callId: string) => `/api/twilio/voice/done${qs({ callId })}`,
  recording: (callId: string) => `/api/twilio/recording${qs({ callId })}`,
};

/** Path to go to after question q is finished. */
export function nextAfter(callId: string, q: number): string {
  return q + 1 < QUESTIONS.length ? paths.ask(callId, q + 1, 1) : paths.reading(callId);
}

export function greetingTwiml(base: string, callId: string, firstName: string): string {
  const r = new VoiceResponse();
  say(r, `Hello ${firstName}. This is HeartLine, your daily heart check-in from your care team.`);
  r.pause({ length: 1 });
  say(r, `I will ask three short questions. Please answer using the keys on your phone. ${EMERGENCY}`);
  r.pause({ length: 1 });
  r.redirect({ method: "POST" }, base + paths.ask(callId, 0, 1));
  return r.toString();
}

export function unknownCallerTwiml(): string {
  const r = new VoiceResponse();
  say(
    r,
    `Thank you for calling HeartLine. We could not find your phone number in our program. ` +
      `Please contact your care team to enroll. ${EMERGENCY} Goodbye.`,
  );
  r.hangup();
  return r.toString();
}

export function askTwiml(base: string, callId: string, q: number, attempt: number): string {
  const r = new VoiceResponse();
  const question = QUESTIONS[q];
  const gather = r.gather({
    input: ["dtmf"],
    numDigits: 1,
    timeout: 8,
    method: "POST",
    action: base + paths.answer(callId, q, attempt),
    actionOnEmptyResult: false,
  });
  gather.say(VOICE, "").prosody(
    { rate: "90%" },
    `Question ${q + 1}. ${question.prompt} Press 1 for yes. Press 2 for no. Press 3 if you are not sure.`,
  );
  // Reached only when no key was pressed.
  appendRetryOrMoveOn(r, base, callId, q, attempt, "I did not hear a key press.");
  return r.toString();
}

function appendRetryOrMoveOn(r: VR, base: string, callId: string, q: number, attempt: number, why: string) {
  if (attempt < MAX_ATTEMPTS) {
    say(r, `${why} Let me ask again.`);
    r.redirect({ method: "POST" }, base + paths.ask(callId, q, attempt + 1));
  } else {
    say(r, "That's okay. Let's go on.");
    r.redirect({ method: "POST" }, base + nextAfter(callId, q));
  }
}

/** After a key press: valid -> thank and move on; invalid -> retry (or move on after 2 tries). */
export function answerTwiml(base: string, callId: string, q: number, attempt: number, valid: boolean): string {
  const r = new VoiceResponse();
  if (valid) {
    say(r, "Thank you.");
    r.redirect({ method: "POST" }, base + nextAfter(callId, q));
  } else {
    appendRetryOrMoveOn(r, base, callId, q, attempt, "Sorry, please press 1, 2, or 3.");
  }
  return r.toString();
}

export function readingTwiml(base: string, callId: string): string {
  const r = new VoiceResponse();
  say(r, "Last step. I will ask you to read one sentence out loud, in your normal voice.");
  r.pause({ length: 1 });
  say(r, `The sentence is: ${READING_SENTENCE}`);
  r.pause({ length: 1 });
  say(r, `After the beep, please read: ${READING_SENTENCE} Press the pound key when you are done.`);
  r.record({
    maxLength: 15,
    playBeep: true,
    timeout: 5,
    finishOnKey: "#",
    trim: "do-not-trim", // keep leading/trailing silence: needed for the noise (SNR) estimate
    method: "POST",
    action: base + paths.done(callId),
    recordingStatusCallback: base + paths.recording(callId),
    recordingStatusCallbackMethod: "POST",
    recordingStatusCallbackEvent: ["completed"],
  });
  // If nothing was recorded Twilio continues here.
  r.redirect({ method: "POST" }, base + paths.done(callId));
  return r.toString();
}

export function closingTwiml(firstName: string): string {
  const r = new VoiceResponse();
  say(
    r,
    `Thank you, ${firstName}. Your answers have been sent to your care team. ` +
      `A nurse may call you if anything has changed. ${EMERGENCY} Goodbye.`,
  );
  r.hangup();
  return r.toString();
}
