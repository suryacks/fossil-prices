# Voiceover script (about 1:58; read at a normal pace)

Record in one take on your phone (Voice Memos is fine) in a quiet room. Leave about a second of silence at the start.
Then put the file at `video/voice.m4a` and run `python animate_video.py --voice video/voice.m4a`.

**[0:00 – 0:13] Netflix slide**
Ask an AI assistant what Netflix Premium costs, and Claude says twenty-four ninety-nine. It's twenty-six ninety-nine. That old price is a fossil: a price that used to be real.

**[0:13 – 0:30] What we built**
Fossil Prices is an eval for exactly this. We built a price table for twenty subscriptions. Every current price is checked against the official page, and every old price is dated with archive snapshots. Then we asked each model about a hundred ninety-eight prices, three times each, with and without web search.

**[0:30 – 0:50] First chart: the real-world test**
First, the real-world test: real questions, and the model does its own web search. Without search, about thirty percent of answers quote a dead price, mostly too low. Search fixes most of it for Sonnet, down to one percent. But the smaller Haiku still quotes old prices about one time in ten.

**[0:50 – 1:08] Tone slide**
For Claude Sonnet, search changes the tone too. Without search, every wrong answer said it couldn't confirm the price. With search, none did, and every one cited a source. Budget questions are worse: about a third were steered by an old price, with or without search.

**[1:08 – 1:35] Main chart: the stress test**
Now a stress test. We control the search results: the official price page, plus zero to three outdated pages. When pages are labeled or dated, the model almost always picks the official price. Strip the dates and sources, and with three outdated pages, about a quarter of answers won't choose. They say the sources disagree. Only a few pick the old price. So labels and dates are what protect the model.

**[1:35 – 1:47] Grader slide**
Every grade is checkable. The price grader is deterministic, and we checked both graders against blind human labels.

**[1:47 – 1:58] Repro slide**
Everything reproduces with one command: make all. Fossil Prices, by Surya and Ved.
