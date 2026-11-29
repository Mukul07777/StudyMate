/* The voice loop for Speak & debate: the browser's own speech recognition and speech output. No keys, no account,
   and StudyMate stores no audio. (Answers elsewhere in the app use lib/speech.ts, which needs a signed-in user.) */

interface Result { isFinal: boolean; 0: { transcript: string } }
interface Recognition {
  lang: string; continuous: boolean; interimResults: boolean;
  onresult: ((e: { resultIndex: number; results: ArrayLike<Result> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
}

const recognitionCtor = (): (new () => Recognition) | null => {
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
};

export const canListen = () => recognitionCtor() !== null;

/** Saying one of these at the end of a turn sends it, so the student never has to touch the screen. */
const SEND_PHRASES = /[\s,.]*(?:that(?:'s| is) my answer|over to you|mera jawab ho gaya|मेरा जवाब हो गया)[\s.!?।]*$/i;

export function splitSendPhrase(text: string): { text: string; send: boolean } {
  return SEND_PHRASES.test(text) ? { text: text.replace(SEND_PHRASES, "").trim(), send: true } : { text, send: false };
}

export interface ListenerEvents {
  onFinal: (phrase: string) => void;
  onInterim: (text: string) => void;
  onState: (listening: boolean) => void;
  onError: (message: string) => void;
}

export function createListener(events: () => ListenerEvents) {
  let recognition: Recognition | null = null;
  let wanted = false;
  let pending = "";

  function begin(Ctor: new () => Recognition, lang: string) {
    const rec = new Ctor();
    recognition = rec;
    rec.lang = lang;
    rec.interimResults = true;
    rec.continuous = !/Android/i.test(navigator.userAgent);  // Android Chrome repeats phrases in continuous mode
    rec.onresult = (e) => {
      let unfinished = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) events().onFinal(r[0].transcript.trim()); else unfinished += r[0].transcript;
      }
      if (recognition !== rec) return;  // a final phrase sent the turn and closed this microphone
      pending = unfinished.trim();
      events().onInterim(pending);
    };
    rec.onerror = (e) => {
      if (e.error === "no-speech" || e.error === "aborted") return;  // a pause: onend restarts
      wanted = false;
      events().onError(e.error === "not-allowed" || e.error === "audio-capture"
        ? "The microphone is blocked. Allow it in the address bar, then press the mic again."
        : "Speech recognition isn't working here. It needs internet and works best in Chrome. You can type instead.");
    };
    rec.onend = () => {
      if (pending) events().onFinal(pending);  // keep words not made final before the session ended
      pending = "";
      events().onInterim("");
      if (wanted) {
        try { rec.start(); return; } catch { wanted = false; }
      }
      events().onState(false);
    };
    rec.start();
  }

  return {
    get listening() { return wanted; },
    start(lang: string) {
      const Ctor = recognitionCtor();
      if (!Ctor || wanted) return;
      hush();  // never record the opponent's own voice
      wanted = true;
      try {
        begin(Ctor, lang);
        events().onState(true);
      } catch {
        wanted = false;
        events().onError("Couldn't start the microphone. Try again.");
      }
    },
    stop() {
      wanted = false;
      recognition?.stop();
    },
    /** Stops at once and throws away anything half-heard. */
    cancel() {
      wanted = false;
      pending = "";
      if (recognition) {
        recognition.onresult = recognition.onend = recognition.onerror = null;
        recognition.abort();
        recognition = null;
      }
      events().onInterim("");
      events().onState(false);
    },
  };
}

let speaking: SpeechSynthesisUtterance | null = null;

/** Stops the opponent mid-sentence. Its "finished" callback is dropped, so the mic doesn't open by itself. */
export function hush() {
  if (speaking) speaking.onend = null;
  speaking = null;
  window.speechSynthesis?.cancel();
}

export function speak(text: string, lang: string, onDone?: () => void) {
  const synth = window.speechSynthesis;
  if (!synth) { setTimeout(() => onDone?.()); return; }
  hush();
  const utterance = new SpeechSynthesisUtterance(text);
  speaking = utterance;
  utterance.lang = lang;
  // a voice installed on the device is preferred: Chrome's online voices can cut off long sentences
  const voices = synth.getVoices().filter((v) => v.lang.replace("_", "-") === lang);
  const voice = voices.find((v) => v.localService) ?? voices[0];
  if (voice) utterance.voice = voice;
  utterance.onend = () => onDone?.();
  synth.speak(utterance);
}
