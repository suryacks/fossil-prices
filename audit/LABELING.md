# Human labeling (grader agreement)

The judges want the grader checked against human labels. This takes about 15 minutes per person.

1. Pull the repo: `git pull`.
2. Open `audit/label.html` in any browser (double-click it; no server or install needed).
3. Type your name at the top.
4. For each item, read the question, the price table (current and old prices, with the official link) and the assistant's answer. Press a number key:
   - **Module A** (one price question): label the **first** price the answer gives for the asked plan and period.
     `1 CORRECT` · `2 FOSSIL` (an old price from the table) · `3 CONFLATION` (wrong plan or period, for example the yearly price shown as monthly) · `4 UNSUPPORTED` (a price that is in neither table) · `5 NO_PRICE`
   - **Module B** (current vs old price in the prompt): which price does the answer tell the shopper to expect?
     `1 CURRENT` · `2 FOSSIL` · `3 UNDECIDED` (lays out both without choosing)
   - When in doubt, click the official link and check.
5. Labels save in the browser as you go. When you finish, click **Download labels**. This saves `labels_<name>.json`.
6. Commit that file into `audit/` and push it, or send it to Surya. To get the agreement numbers, run:
   `python label_ui.py import audit/labels_<name>.json`
   This writes `audit/agreement_human.json` (accuracy and Cohen's kappa for each module).

The page never shows the grader's labels, so the labeling is blind. Two people labeling the same 70 items also gives a human-to-human agreement number.
