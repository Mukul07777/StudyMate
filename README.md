# StudyMate: don't write it, argue it

Voice-first study partner for students in India. Theme: **Inclusive education**.

Students are asked to write long answers. StudyMate lets them **say** the answer instead, then argues back until the
idea holds up, and hands them the answer written down.

## Run it

```bash
docker compose up --build
```

Open <http://localhost:3000> in **Chrome** and allow the microphone. No keys and no `.env` file are needed.
The first build takes several minutes.

## Speak & debate (the main feature)

On the front page, scroll to **Speak & debate** and press **Start speaking**, or open <http://localhost:3000/debate>.

1. Pick a question, or speak your own.
2. Say your long answer.
3. StudyMate pushes back out loud with three challenges. Defend your answer by speaking.
4. Get a report: what held up, what to strengthen, and your answer written down to copy or download.

Say "that's my answer" to send a turn. No account is needed.

| | Practice mode (no key) | AI mode (`GEMINI_API_KEY` set) |
| --- | --- | --- |
| Challenges | Prepared counter-arguments for the ideas you haven't mentioned | The AI attacks the weakest part of what you said |
| Own questions | Checks the shape of the argument: meaning, reason, example, other side | Any subject |
| Written answer | Your words, tidied | Your ideas, organised into an exam-style answer |
| Languages | English / Hinglish | English / Hinglish and Hindi |

Practice mode matches words. It shows which ideas you mentioned, **not** whether your claims are correct.

## Study by voice (sign up first)

- **Practice and mock tests:** press **Answer by voice**, then say "option B", "sure" or "not sure", "next",
  "previous", "mark for review", "read the question", "submit the test" and "yes submit". For number questions, say the number.
- **During a lecture:** turn on **Say "Hey StudyMate"**. Say "Hey StudyMate" or "Stop StudyMate", ask your doubt, hear the
  answer, then say "continue". A YouTube lecture added by link pauses by itself; a video in another tab has to be paused
  there. Plain "stop" is ignored on purpose, because lectures say it often. Use headphones.
  Without an AI key the answer comes from your lecture notes only.
- Commands are rules on the browser's speech recognition. They need Chrome and internet.

## The rest of StudyMate

The front page shows everything; sign up to use:

- **Live lecture:** reads the board of a lecture with its own OCR model and writes notes, with captions and pop quizzes.
- **Practice and tests:** practice sets, full mock tests, flashcards, formula book, last-day revision.
- **Finding gaps:** weak spots, root cause, Gap Genome, checking photographed working.
- **Planning:** a personal study plan and Prep Hub.
- **Together:** study rooms, classes for teachers, parent view, leaderboard, Ask a senior, mentors.

Features that need a key (AI answers, payments, Google sign-in, email) stay off or fall back to offline behaviour
without it.

## Where it comes from

StudyMate builds on our earlier study platform. Added for this hackathon: **Speak & debate** and its
practice-mode debater, its section on the front page, and a start-up that needs no keys or `.env` file.
Main files: `backend/app/services/debate.py`, `backend/app/api/debate.py`, `frontend/src/pages/Debate.tsx`,
`frontend/src/lib/voiceChat.ts`, `backend/start.py`.

## Optional keys

Copy `.env.example` to `.env`, fill in what you have, and restart. `GEMINI_API_KEY`
(<https://aistudio.google.com/apikey>) turns on the AI opponent and the app's AI features.

## Limits

- Voice input uses the browser's speech recognition. It needs internet, works best in Chrome, and can mishear.
  Transcripts are editable, and typing works where recognition is missing.
- The microphone needs `localhost` or HTTPS.
- Speak & debate stores nothing: refreshing the page clears the debate.
- In AI mode the question and transcript text are sent to the AI provider.

## Development

Windows: double-click `run.bat` (Python 3.11 or 3.12 and Node.js 20+), then open <http://localhost:8000>.
With `run.bat`, keys go in `backend/.env`.
Tests: `cd backend && python -m pytest`.
