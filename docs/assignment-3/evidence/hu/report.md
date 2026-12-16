# Assignment 3 · Household console and verification

Integration text for the team report, 16 December 2026. [Run instructions](run.md) · [Evidence](evaluation.md) · [Editable interaction diagram](flow.svg)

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

The two pre-change walkthroughs covered [one first-time user](feedback-1216/U01.md) and [one returning user at a narrow window width](feedback-1216/U02.md). The first user missed the stop receipt and interpreted it after seeing a screenshot. Generic event names also made takeover hard to locate. The returning user saw a configuration prompt after leaving the preparation box unchecked. Both distinguished completion from garment quality and recognized manual intervention. The updated interface labels handovers in replay and explains missing confirmation beside the checkbox. Automated checks passed. A second first-time participant and post-change walkthroughs are still needed.

[Two simulation pilots](handoff-1216/README.md) each tested six pairs on the same garment. In each pilot, all three early-opening trials without recovery requested help and ended early. All three with a fixed retry completed without requesting help. The direct-contact pilot met the candidate quality limits in 0 of 12 runs. The simplified grasp pilot met them in 9 of 12. The second pilot also changed the trajectory and fabric parameters. Neither pilot supplied stop confirmation for those same runs. Help requests do not measure time spent supervising.

Codex recorded visual judgments for 52 masked windows from 15 trials before reading the observation metadata. Seven windows were ambiguous. Seven planned releases were counted separately. The provisional comparison requires the original window key and a separate human review.

## 6. Development iteration

An initial automated check treated any new adapter message during replay as a replay side effect. Case C failed. A separate controller run with a fake clock and no browser reproduced a second HALT after the adapter heartbeat expired. The revised test checks network silence while moving the replay cursor and rejects any new motion. It explicitly reports the controller's independent HALT. This distinction matters because a test that suppresses the controller to make replay look quiet would hide a real failure path.

## 7. User risks

| Impact and likelihood | Trigger and current control | Remaining check |
|---|---|---|
| High, reproduced in software | A stop receipt arrives without a measurement. The interface and controller deny takeover. | Zhang and Hu to compare queue and velocity readings during integration |
| High, frequency unknown | A stale tab submits an earlier generation. The controller rejects it. | Hu to repeat with a workstation disconnect and a fresh session |
| Medium, user frequency unknown | A completed fold lacks quality evidence. Six separate result fields preserve uncertainty. | Hu to check the revised interface with another first-time user |

## 8. AI tools reflection

Codex used the A3 role brief, the interface examples and the shared controller to implement the gateway and to draft tests and presentation material. The task constraint was to complete Hu's current assignment and submit a PR while excluding literature work. The assistant also checked terminal meshes and drafted visual annotations after seeing batch summaries. The team must keep these diagnostics separate from personal blind judgments. The assistant could connect request IDs to journal entries, but its initial message-count assertion confused correlation with causation. [The independent control](../../../../tests/a3_ui/test_gateway.py) improved the evidence. Git, Python unittest, SQLite and Playwright supplied reproducible observations. They cannot confirm that a household user understood the page.

[Ma's notes](../ma/defense.md) document Codex assistance with the controller and failure testing. Zhang's tool record and the members' personal review time remain unconfirmed. Token totals, billed amounts and individual hours were not recorded for this submission. The browser experiment used no rented GPU. Reviewers still need to check the wording, the independent labels and the actual demonstration.

## 9. Contributions for member verification

| Member | Traceable work | Confirmation still required |
|---|---|---|
| 胡知鱼 | [Gateway](../../../../a3/gateway/), [browser](../../../../prototypes/a3/), [tests](../../../../tests/a3_ui/), timing sample, [AI-assisted diagnostics](handoff-1216/README.md), diagram and [presentation draft](presentation.md) prepared with Codex | Personal review, another first-time user, post-change testing, blind labels and rehearsal |
| 马祥珲 | [Controller, authorization and detector experiments](../ma/README.md) merged in PR #37 | Technical sign-off for this integration and final contribution statement |
| 张茗博 | [Historical simulation and video](../../../research/zhangmingbo/pre-abc-evidence-20261109/Z3/index.html) used for playback | [Workstation artifacts and recordings](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/releases/tag/zhang-a3-workstation-20261216) received. Personal contribution statement pending |

This index attributes artifacts to workstreams. Each member must verify their own contribution before submission.
