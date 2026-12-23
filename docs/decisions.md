# Decisions that still hold

Standing decisions, newest first: what was decided, why, and what would reopen it. Delete a row when it stops being true. The design notes up to December 2026 are in the [roadmap of v1.698.0](https://github.com/protocol/perun/blob/v1.698.0/docs/roadmap.md).

| Date | Decision | Why | Reopen when | Source |
|---|---|---|---|---|
| 2026-12-23 | Raw benchmark runs live at the tags `v1.697.0` and `v1.698.0`, not in the tree, except those [CONTRIBUTING.md](../CONTRIBUTING.md) keeps; git history is not rewritten. | The tree fell from about 96,000 files to under 10,000, and old clones keep working. | A clone limit counts history, not files. | #2531, #2722, #2734 |
| 2026-12-07 | For a diff or pull request use `/code-review`; use Perun for whole repositories and its domain checklists. | On 22 public cases `/code-review` found more of the known bugs. | A preregistered run shows Perun level or ahead. | [README](../README.md) |
| 2026-12-04 | A proposed security check is built only when its bug class occurs in counted code and its proof case passes. | Four of the first five proposals showed no new finding and no fewer false alarms. | A real case turns up. | #2441 |
| 2026-11-17 | Installs with the operating layer (on by default with `--with-delivery` and `--full`) update themselves unless that is turned off, but wait 72 hours after a release first appears. Other installs: [Update now](getting-started.md#update-now). | A bad release can be withdrawn before it spreads. | Signed releases make a shorter wait safe. | [SECURITY.md](../SECURITY.md) |
| 2026-10-16 | No usage telemetry. | Perun is instructions, not a service. | A survey with counts cannot show how widely Perun is used. | [Old roadmap](https://github.com/protocol/perun/blob/v1.698.0/docs/roadmap.md) |
| 2026-10-16 | No more variants of the short review card to win back missed findings. | The best of three variants failed on the held-out cases (22 cases; F1 0.036 lower, interval from 0.194 lower to 0.095 higher). | There is a new idea and a plan to test it on held-out cases. | [Old roadmap](https://github.com/protocol/perun/blob/v1.698.0/docs/roadmap.md) |
| 2026-10-16 | No further hosts until the listed ones are smoke-tested. | On that day only one of the 19 listed hosts had been tested on a real host. | The listed hosts are tested or marked "not tested". | #1568, [old roadmap](https://github.com/protocol/perun/blob/v1.698.0/docs/roadmap.md) |
| 2026-09-11 | About ten skills. A new one is added only if it cannot be a reference in an existing skill, or needs its own safety boundary. | Every skill costs context in each session. | A skill is retired or split with evidence. | #66 |
