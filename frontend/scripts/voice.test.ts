/* Voice command rules. Run: npm run test:voice */
import assert from "node:assert/strict";
import { parseAnswerCommand, parseLectureCommand, parseWake, tidyFillers } from "../src/lib/voiceCommands";

const choose = (index: number) => ({ kind: "choose", index });

// choosing
assert.deepEqual(parseAnswerCommand("Option B.", 4), choose(1));
assert.deepEqual(parseAnswerCommand("option bee", 4), choose(1));
assert.deepEqual(parseAnswerCommand("um okay answer see please", 4), choose(2));
assert.deepEqual(parseAnswerCommand("D", 4), choose(3));
assert.deepEqual(parseAnswerCommand("the second one", 4), choose(1));
assert.deepEqual(parseAnswerCommand("विकल्प तीन", 4), choose(2));
assert.equal(parseAnswerCommand("option d", 3), null);
// thinking aloud is not an answer
assert.equal(parseAnswerCommand("I think the second one is right", 4), null);
assert.equal(parseAnswerCommand("see", 4), null);
assert.equal(parseAnswerCommand("to", 4), null);

// true or false
assert.deepEqual(parseAnswerCommand("true", 2), { kind: "truth", value: true });
assert.deepEqual(parseAnswerCommand("answer false", 2), { kind: "truth", value: false });

// confidence and moving around
assert.deepEqual(parseAnswerCommand("sure", 4), { kind: "sure" });
assert.deepEqual(parseAnswerCommand("I'm not sure", 4), { kind: "unsure" });
assert.deepEqual(parseAnswerCommand("next question", 4), { kind: "next" });
assert.deepEqual(parseAnswerCommand("go back", 4), { kind: "previous" });
assert.deepEqual(parseAnswerCommand("mark for review", 4), { kind: "mark" });
assert.deepEqual(parseAnswerCommand("read the question", 4), { kind: "read" });
assert.deepEqual(parseAnswerCommand("submit the test", 4), { kind: "submit" });
assert.equal(parseAnswerCommand("submit", 4), null);  // one stray word never ends a test

// typed-number questions
assert.deepEqual(parseAnswerCommand("answer is minus 2 point 5", 0, true), { kind: "value", value: "-2.5" });
assert.deepEqual(parseAnswerCommand("42", 0, true), { kind: "value", value: "42" });
assert.deepEqual(parseAnswerCommand("seven", 0, true), { kind: "value", value: "7" });

// the wake phrase
assert.deepEqual(parseWake("Hey StudyMate, why is torque a vector?"), { rest: "why is torque a vector" });
assert.deepEqual(parseWake("so the force is hey study mate"), { rest: "" });
assert.deepEqual(parseWake("stop study mate"), { rest: "" });
assert.deepEqual(parseWake("studymate stop"), { rest: "" });
assert.equal(parseWake("we stop here"), null);
assert.equal(parseWake("this study material is good"), null);

assert.equal(parseLectureCommand("Continue."), "resume");
assert.equal(parseLectureCommand("resume the lecture"), "resume");
assert.equal(parseLectureCommand("never mind"), "cancel");
assert.equal(parseLectureCommand("why does it continue to spin"), null);

assert.equal(tidyFillers("um so the uh earth is, hmm, tilted"), "so the earth is, tilted");

console.log("ALL VOICE TESTS PASS");
