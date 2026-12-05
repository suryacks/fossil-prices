# Voiceover script (1:58; read at a normal pace)

Record in one take (Voice Memos is fine) in a quiet room. Leave about a second of silence at the start.
Then put the file at `video/voice.m4a` and run `python animate_video.py --voice video/voice.m4a`.
The video already has quiet sound effects; the voice is mixed on top and the effects drop 6 dB under it.

**[0:00 – 0:13]**
Ask an AI what Netflix Premium costs. Claude says twenty-four ninety-nine. It's actually twenty-six ninety-nine. That's a fossil price: one that used to be true. We built an eval to measure them.

**[0:13 – 0:30]**
We tracked real prices for twenty subscriptions, like Netflix and Spotify. Current prices come from each company's own page, and old prices are dated from internet archives. Then we asked Claude and Gemini about two hundred price questions, with and without web search.

**[0:30 – 0:50]**
Without web search, every model gave an outdated price on about a third of questions, almost always too low, by about a hundred dollars a year. With web search, simple "how much is it" questions are mostly fixed: one to three percent.

**[0:50 – 1:08]**
But people ask what to buy. "Best streaming service under fourteen dollars?" Even with web search, one in four picks used an old price, even Claude Opus. Most chose Apple TV at twelve ninety-nine, from outdated review sites. It's fourteen ninety-nine now.

**[1:08 – 1:35]**
To see why, we ran a controlled test: the official price page plus up to three outdated pages. When pages show dates or the official page is labeled, every model almost always gets it right. Remove those clues, and smaller models get confused. With three old pages, Haiku misses sixty-three percent of the time. Opus was almost never fooled. The fix for brands: date and label your pricing page.

**[1:35 – 1:47]**
We checked our grader against blind human labels: seventy to eighty percent agreement, and where they differ, the grader is stricter.

**[1:47 – 1:58]**
All code and data are public, and one command reproduces every number. Fossil Prices, by Surya and Ved.
