---
description: Veche council on a decision
argument-hint: "<the decision, one sentence>"
disable-model-invocation: true
---
Convene the council on: $ARGUMENTS. If $ARGUMENTS is empty, reply only "Name the one decision in one sentence." and stop.

**First choice:** if you can start helper agents, follow `idea-critic`'s `references/in-session.md`: packet, council helper, evil twins, record. Before the first helper starts, tell the user in one line: no extra key, but their own plan or key pays: 400,000 to 900,000 tokens by the host's count, more with many calls, and 15 minutes to two hours. A small decision stays inline. Then show the user the decision and stop: a yes is no permission to act. Ask nothing that the user has already answered or left to you. If you can't start helpers, run the three hats yourself, write both record lines as `<verdict> inline` (section 1 of that page) and name the script below as the stronger way.

**Only when the user wants seats on different models:** `idea-critic`'s `scripts/veche.py` (read its `references/council.md`). It makes paid model calls (up to 12), so convene only for a high-stakes, hard-to-undo call.
Before running it, ask the user three things in plain words, one at a time, and wait for each answer. Skip each question that the user has already answered or left to you:

1. How bad is it if this goes wrong: low, medium or high? (`--stakes`)
2. Can it be undone cheaply, or is it a one-way door: easy or hard? (`--reversibility`)
3. What should the options be judged on, and how much does each matter? For example impact 3, cost 2, risk 3.
   (`--criteria name:weight,...`.) Whenever criteria are given, collect or derive at least two options, the claim
   itself among them, each as an `--option` (a short name such as `ship`, no spaces); "do-nothing" is added for them. veche.py refuses criteria without options.

Then run `veche.py` with those flags, the decision as `--claim`, its strongest version (`--steelman`), `--twin`,
`--max-calls 12`, and `--cmd` set as in the example run in `references/council.md` (a command that reads the prompt on stdin and prints
the answer). If it prints `NOT_CONVENED`, say so and fall back to the inline `idea-critic` hats. Show the decision,
kill criteria, leading metric and review date.
