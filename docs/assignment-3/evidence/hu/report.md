# Assignment 3 · Household console and verification

Integration text for the team report, 17 December 2026. [Run instructions](run.md) · [Evidence](evaluation.md) · [Editable interaction diagram](flow.svg)

## 2. Refined design

A household user needs to know whether to wait while a sleeve is being recovered. The A2 classroom prototype demonstrated the proposed interaction locally. In A3 the browser submits a request to the local gateway. The task controller determines the available actions. It distinguishes task progress, evidence of rest and the current authority. A user can request assistance after pausing. Returning control immediately disables adjustment, even if the controller later rejects the return. A disconnected user has to authenticate again and bind the existing task before choosing the next action.

| Reason for change | Design decision | Requirement and check |
|---|---|---|
| A pause label could imply that adjustment is available | Display the stop acknowledgement separately and check permissions on each submission | FR08, UC05, T06 |
| The historical recording includes internal simulation geometry | Keep recorded observations separate from the active task and preserve their source | FR10–11, T08 |
| Reloading a page could repeat an action | Read a fresh snapshot, match the request and never submit on load | FR04, T01, T13 |
| Household and maintenance views have different responsibilities | Resolve identity on the server, reject cross-role requests and omit identifiers in exports | FR15–16, T12, T14 |

## 3–4. Implementation and evaluation

The [combined run](combined.json) used the shared entry point with an isolated scorer and a software adapter. A rejected preparation attempt created no task. The subsequent task produced 98 events. The first recovery order followed acceptance and a durable dispatch preparation. A later check established a local hold, while final garment quality remained unassessed.

On one Windows host, 20 synthetic tasks generated 100 distinct browser requests. The 95th percentiles were 16 ms to read the queue receipt and 47 ms to display a matching state, measured with a browser clock and two animation frame callbacks. The [measurements](timing.json) exclude video, reading and device latency. The sample supports immediate refresh after submission. Passive notification latency under workstation load remains open.

The two pre-change walkthroughs covered [one first-time user](feedback-1216/U01.md) and [one returning user at a narrow window width](feedback-1216/U02.md). The first user missed the stop receipt and interpreted it after seeing a screenshot. Generic event names also made takeover hard to locate. The returning user saw a configuration prompt after leaving the preparation box unchecked. Both distinguished completion from garment quality and recognized manual intervention. The updated interface labels handovers in replay and explains missing confirmation beside the checkbox. Automated checks passed. [Follow-up records](feedback-1216/follow-up.md) cover a second first-time user and both returning participants after the change. Both first-time users started independently within 120 seconds. Only one interpreted the receipt live. The other needed a screenshot. In the repeat sessions one user identified both handovers without expanding any entries. The narrow-screen user corrected a deliberately omitted checkbox after a prompt to try that path. The temporary loss of the control label during adjustment and the distinction between returning control and passing inspection still caused uncertainty.

[Two simulation pilots](handoff-1216/README.md) each tested six pairs on the same garment. In each pilot, all three early-opening trials without recovery requested help and ended early. All three with a fixed retry completed without requesting help. The direct-contact pilot met the candidate quality limits in 0 of 12 runs. The simplified grasp pilot met them in 9 of 12. The second pilot also changed the trajectory and fabric parameters. Neither pilot supplied stop confirmation for those same runs. Help requests do not measure time spent supervising.

The [revised review](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/8124e324a096ea13daf49a631e6acf72a30ff9d3/docs/assignment-3/evidence/hu/review-1216/README.md) covers 52 windows from 15 trials. Excluding seven planned releases leaves 45 expected holds. The first labels were 31 held, 11 not held and 3 uncertain. The fingers obscured the contact point in W008, W020 and W022. The revised counts are 28 held, 11 not held and 6 uncertain. Five entries across P3 and P4 preserve handwritten judgments. The remaining entries draw on images and measurements. Prior knowledge of the actions and results limits any claim of independent assessment.

[Four browser tasks](verification-1217.md) matched all 294 replay events to the controller journal. An independent check of the [eight workstation cases](../zhang/review-1217.md) confirmed 32 stop windows using 505 samples. For A, C and B, a [request check](../../../../tests/a3_ui/test_workstation_replay.py) matched all six start and termination requests to the corresponding journal entries. The three read-only replays contained 41, 10 and 54 events. The workstation driver operated the browser automatically. The three-person session remains pending.

## 6. Development iteration

An initial automated check treated any new adapter message during replay as a replay side effect. Case C failed. A separate controller run with a fake clock and no browser reproduced a second HALT after the adapter heartbeat expired. The revised test checks network silence while moving the replay cursor and rejects any new motion. It explicitly reports the controller's independent HALT. This distinction matters because a test that suppresses the controller to make replay look quiet would hide a real failure path.

## 7. User risks

| Impact and likelihood | Trigger and current control | Remaining check |
|---|---|---|
| High, reproduced in software | A stop receipt arrives without a measurement. The interface and controller deny takeover. | Zhang and Hu to compare queue and velocity readings during integration |
| High, frequency unknown | A stale tab submits an earlier generation. The controller rejects it. | Hu to repeat with a workstation disconnect and a fresh session |
| Medium, user frequency unknown | A completed fold lacks quality evidence. Six separate result fields preserve uncertainty. | Both first-time users distinguished quality from completion. Check the distinction on a larger sample |

## 8. AI tools reflection

| Tool and task | What worked and what failed | Review and evidence |
|---|---|---|
| Codex assisted with the gateway and browser tests. The brief required the controller to decide when adjustment was allowed. | Tracking request IDs helped identify the right task. An early check counted all messages during replay and treated an independent stop as a browser action. | The [gateway tests](../../../../tests/a3_ui/test_gateway.py) isolate controller traffic. The [new comparison](compare_replay.py) checks browser requests, journal events and results separately. |
| Codex assisted with visual review and report drafting. The review required preservation of original labels and separate treatment of planned releases. | Three held labels conflicted with the visibility rule. A stable hand position cannot establish cloth contact. | [PR #42](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/8124e324a096ea13daf49a631e6acf72a30ff9d3/docs/assignment-3/evidence/hu/review-1216/README.md) preserves the original wording and shows the revised denominator and labels. Five handwritten entries remain distinguishable. Future blind assessment needs fresh samples. |
| Codex assisted with controller failure tests. | A read-only ledger exposed an action sent before the failed write. Checking the write before dispatch reduced unintended sends from one to zero in this test. | [Controller evidence](../ma/defense.md) documents the failure and added commit time. Device records still need reconciliation on restart. |

Git preserved revisions. Python unittest, SQLite and Playwright supplied repeatable checks. Only participant observations revealed that a temporary change in the control label could be confusing. Review work included preserving original responses, checking conflicting labels and comparing the replay with the journal. Token use, payments and individual hours were not recorded. The local browser checks used no rented GPU. Zhang's personal AI usage and costs require his confirmation.

## 9. Contributions for member verification

| Member | Completed work and evidence | Presentation responsibility | Personal verification |
|---|---|---|---|
| 胡知鱼 | Designed the [household interface](../../../../prototypes/a3/) and [gateway](../../../../a3/gateway/). Collected [walkthroughs](feedback-1216/follow-up.md), documented P3 and P4, checked [browser replays](verification-1217.md) and integrated the [slides and script](presentation.md). | Slides 1, 4, 5 and 8 | Pending |
| 马祥珲 | Implemented the [controller, authority checks and detector comparison](../ma/README.md). Tested write failures, checked [integration evidence](../ma/integration.md) and prepared the technical report draft. | Slides 2, 6 and 9 | Pending |
| 张茗博 | Built the [simulation and measurement runs](../zhang/workstation-1216.md), supplied recordings, checked [trial identifiers](../zhang/reconciled-1217.json) and delivered [eight workstation cases](../zhang/review-1217.md). | Slides 3 and 7, demonstration controls | Pending |

Each member should verify their own row, identify any corrections and record the date and reviewed revision before submission. Speaking roles describe the plan.
