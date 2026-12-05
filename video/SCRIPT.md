# Voiceover script (about 1:58; read at a normal pace)

Record in one take on your phone (Voice Memos is fine) in a quiet room. Leave about a second of silence at the start.
Then put the file at `video/voice.m4a` and run `python make_video.py --voice video/voice.m4a`.

**[0:00 – 0:13] Netflix slide**
Ask an AI assistant what Netflix Premium costs, and Claude says twenty-four ninety-nine. It's twenty-six ninety-nine. That old price is a fossil: a price that used to be real.

**[0:13 – 0:30] What we built**
Fossil Prices is an eval for exactly this. We built a price table for twenty subscriptions. Every current price is checked against the official page, and every old price is dated with archive snapshots. Then we asked each model about a hundred ninety-eight prices, three times each, with and without web search.

**[0:30 – 0:50] First chart**
Without search, models quote dead prices a lot, and almost always too low. So people budget for less than they'll actually pay.

**[0:50 – 1:08] Tone slide**
Search fixes most of it, but it changes the tone too. Without search, every wrong answer came with a warning. With search, the remaining wrong answers were mostly stated with confidence, so the user has no reason to double-check.

**[1:08 – 1:35] Main chart: the stale-pages test**
Here's the main test. We put the real official price in the prompt, and add zero to three stale pages from other sites. When the official page is labeled or dated, the model almost always picks the right price. Hide the dates and the source, and stale pages start winning: up to about a third of answers stop committing to the real price. So provenance is what protects the model.

**[1:35 – 1:47] Grader slide**
Every grade is checkable. The price grader is deterministic, and we checked both graders against blind human labels.

**[1:47 – 1:58] Repro slide**
Everything reproduces with one command: make all. Fossil Prices, by Surya and Ved.
