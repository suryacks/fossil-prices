# Voiceover script (about 1:58; read at a normal pace)

Record in one take on your phone (Voice Memos is fine) in a quiet room. Leave about a second of silence at the start.
Then put the file at `video/voice.m4a` and run `python animate_video.py --voice video/voice.m4a`.

**[0:00 – 0:13] Netflix slide**
Ask an AI assistant what Netflix Premium costs, and Claude says twenty-four ninety-nine. It's twenty-six ninety-nine. That old price is a fossil: a price that used to be real.

**[0:13 – 0:30] What we built**
Fossil Prices is an eval for exactly this. We built a price table for twenty subscriptions. Every current price is checked against the official page, and every old price is dated with archive snapshots. Then we asked each model about a hundred ninety-eight prices, three times each, with and without web search.

**[0:30 – 0:50] First chart: the real-world test**
First, the real-world test: real questions, and the model does its own web search. Without search, every model quotes a dead price twenty-seven to forty percent of the time, mostly too low. With search, direct price questions are basically fixed: three percent for Haiku, one percent for Sonnet.

**[0:50 – 1:08] Budget picks**
Budget questions are different. Even with web search, about one in four budget picks used an outdated price, and that includes the strongest model, Opus. For Sonnet, most were Apple TV at twelve ninety-nine, now fourteen ninety-nine, cited from third-party roundups. And Sonnet sounds sure: with search, it never said it couldn't confirm.

**[1:08 – 1:35] Main chart: the stress test**
Now a stress test. We control the search results: the official price page, plus zero to three outdated pages. When pages are labeled or dated, every model almost always picks the official price. Strip the labels and dates, and Haiku gets lost: with three outdated pages, about half its answers won't choose, and one in eight picks the old price. Sonnet slips less. Opus was almost never fooled. So labels and dates protect the smaller models.

**[1:35 – 1:47] Grader slide**
Can you trust the grader? A blind human agreed with it about seventy percent of the time, and eighty for the judge. Where they disagree, the grader is stricter, so the old-price rate isn't inflated.

**[1:47 – 1:58] Repro slide**
Everything reproduces with one command: make all. Fossil Prices, by Surya and Ved.
