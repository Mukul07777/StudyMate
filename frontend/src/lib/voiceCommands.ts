/* What the student said, as a command. Pure text rules, so they can be tested without a microphone.
   A command must be the whole utterance: someone thinking aloud ("I think the second one is...") does nothing. */

export type VoiceCommand =
  | { kind: "choose"; index: number }
  | { kind: "truth"; value: boolean }
  | { kind: "value"; value: string }
  | { kind: "sure" | "unsure" | "next" | "previous" | "skip" | "mark" | "clear" | "read" | "submit" | "confirm" | "cancel" };

export function normalise(text: string): string {
  return text.toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}.\-\s]/gu, " ")
    .replace(/(^|\s)[.-]+(?=\s|$)/g, " ")
    .replace(/\.(?=\s|$)/g, "")
    .replace(/\s+/g, " ").trim();
}

/** "um okay option b please" -> "option b" */
const bare = (text: string) => normalise(text)
  .replace(/^(?:(?:um+|uh+|okay|ok|please|so)\s+)+/, "")
  .replace(/\s+please$/, "");

// how speech recognition tends to write each choice after "option" or "answer"
const CHOICE_WORDS = [
  ["a", "ay", "eh", "one", "1", "first", "पहला", "एक", "ए"],
  ["b", "be", "bee", "two", "to", "too", "2", "second", "दूसरा", "दो", "बी"],
  ["c", "see", "sea", "si", "three", "3", "third", "तीसरा", "तीन", "सी"],
  ["d", "dee", "the", "four", "for", "4", "fourth", "चौथा", "चार", "डी"],
];
// said on its own, only the unmistakable forms count ("see" or "to" alone are ordinary words)
const ALONE = [
  ["a", "one", "1", "first", "पहला"], ["b", "two", "2", "second", "दूसरा"],
  ["c", "three", "3", "third", "तीसरा"], ["d", "four", "4", "fourth", "चौथा"],
];

const PHRASES: [Exclude<VoiceCommand["kind"], "choose" | "truth" | "value">, RegExp][] = [
  ["unsure", /^(?:i m |i am )?(?:not sure|unsure|guessing|just guessing)$|^(?:a )?guess$|^पता नहीं$/],
  ["sure", /^(?:i m |i am )?(?:sure|very sure)$|^lock it(?: in)?$|^पक्का$/],
  ["confirm", /^(?:yes submit|confirm(?: submit)?|yes confirm)$/],
  ["submit", /^(?:submit (?:the )?(?:test|paper)|end (?:the )?test)$/],
  ["next", /^(?:next(?: question| one)?|save and next|अगला(?: सवाल)?)$/],
  ["previous", /^(?:previous(?: question)?|go back|back|पिछला(?: सवाल)?)$/],
  ["skip", /^skip(?: it| this(?: one| question)?)?$/],
  ["mark", /^mark(?: it| this)?(?: for review)?(?: and next)?$/],
  ["clear", /^clear(?: it| (?:the |my )?answer)?$/],
  ["read", /^(?:read|repeat)(?: (?:the )?question| it)?(?: again)?$/],
  ["cancel", /^(?:cancel|never mind|nevermind|back to the test)$/],
];

const DIGIT_WORDS: Record<string, string> = {
  zero: "0", one: "1", two: "2", three: "3", four: "4", five: "5", six: "6", seven: "7", eight: "8", nine: "9", ten: "10",
};

/** `options`: how many choices the question has (0 for a typed-number question, set `numeric`). */
export function parseAnswerCommand(text: string, options: number, numeric = false): VoiceCommand | null {
  const said = bare(text);
  if (!said) return null;

  if (numeric) {
    const m = said.match(/^(?:(?:my )?(?:answer|value)(?: is)? )?(?:(minus|negative) |(-))?(\d+(?:(?:\.| point )\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten)$/);
    if (m) return { kind: "value", value: `${m[1] || m[2] ? "-" : ""}${DIGIT_WORDS[m[3]] ?? m[3].replace(" point ", ".")}` };
  }

  for (const [kind, rule] of PHRASES) if (rule.test(said)) return { kind };

  if (options === 2) {
    if (/^(?:(?:answer|option) )?(?:true|सही)$/.test(said)) return { kind: "truth", value: true };
    if (/^(?:(?:answer|option) )?(?:false|गलत)$/.test(said)) return { kind: "truth", value: false };
  }

  const prefixed = said.match(/^(?:(?:the )?(?:option|answer|choose|select|विकल्प)(?: is)?) (\S+)$/);
  const word = prefixed ? prefixed[1] : said.replace(/^(?:the )?(first|second|third|fourth)(?: one| option)?$/, "$1");
  const index = (prefixed ? CHOICE_WORDS : ALONE).findIndex((forms) => forms.includes(word));
  return index >= 0 && index < options ? { kind: "choose", index } : null;
}

/** "Hey StudyMate", "stop StudyMate" or "StudyMate stop", wherever it falls; `rest` is what was said after it.
 *  Plain "stop" is not enough on purpose: lectures say it all the time. */
const WAKE = /(?:^|\s)(?:(?:hey|hay|hi|ok|okay|stop|हे)\s+study\s*(?:mate|met|meet|mait|made|mat)|study\s*mate\s+stop)(?=\s|$)/;

export function parseWake(text: string): { rest: string } | null {
  const said = normalise(text);
  const m = WAKE.exec(said);
  return m ? { rest: said.slice(m.index + m[0].length).trim() } : null;
}

export function parseLectureCommand(text: string): "resume" | "cancel" | null {
  const said = bare(text);
  if (/^(?:continue|resume|carry on|play|go on|keep going|chalo|aage badho|जारी रखो)(?: the (?:lecture|video))?$/.test(said)) return "resume";
  return /^(?:cancel|never mind|nevermind|close)$/.test(said) ? "cancel" : null;
}

/** Drops the "um"s from dictated text, the way a dictation tool would. */
export function tidyFillers(text: string): string {
  return text.replace(/(^|\s)(?:u+m+|u+h+|e+r+m+|h+m+)(?=[\s,.?!]|$),?/gi, "$1").replace(/\s+/g, " ").trim();
}
