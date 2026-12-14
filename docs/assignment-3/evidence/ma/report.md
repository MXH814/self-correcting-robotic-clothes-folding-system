# Self-Correcting Robotic Clothes Folding System

Group 3 · Assignment 3 · Integration draft, 14 December 2026

These sections document the task controller and its experiments. They include a local browser test and a separate analysis of first-sleeve simulation records. Independent user observations and classroom feedback are pending. The [artifact index](defense.md) tracks the other contributions.

## 1 Summary

When a sleeve slips from a gripper, a household user needs to know whether the folding system can recover, whether to wait and when intervention is safe. Our project studies how a controller should make those decisions while manipulating deformable clothing. We restrict the prototype to one shirt profile on a fixed table with two simulated arms. The intended benefit is less supervision during folding. Measuring that benefit requires both an intervention count and an independent check of the finished garment.

In Part II, a diagnostic demonstration connected RGB observations, a phase-specific anomaly detector, a scripted recovery and a geometric check inside the simulator. That workflow exposed an important design question. Even if a detector reports an unusual image, who decides whether an action may still run after the user has pressed Pause?

We built a task controller that owns permission to act. A software device supplies observations, command receipts and measured-rest fixtures. The controller records each accepted recovery before dispatch, invalidates older commands on a stop and checks permission again immediately before sending. A separate worker computes scores. The user can request a pause during scoring. Acknowledging a stop leaves manual controls locked until the controller receives evidence of rest and an empty queue. Task outcome, local recovery, assistance and final quality remain separate throughout replay.

Ten targeted fault scenarios tested that design. A counterfactual reader that counted every accepted order as a dispatch would have counted three extra actions. The guarded software device recorded zero excess actions. One development failure was especially informative. When storage became read-only between acceptance and dispatch, the first implementation sent one recovery before it detected the error. A second durable check reduced that count to zero on the same fault. Across 102 local file transactions, this extra step took a median of 2.20 milliseconds.

We also replayed two historical RGB trajectories through the original frozen detector and a distance-based alternative. Of 958 records, 148 supported feature scoring and 128 had complete detection windows. Both methods first raised an alert at the same simulated time. Their decisions differed once. At that frame, the alternative detector raised an alert while a simulator-only signal indicated a hold. In a controlled five-frame reconstruction, the controller requested assistance. An independent observer must still determine which interpretation best represents the garment.

We then connected a browser and gateway to the software execution adapter. Eight interruptions while an action awaited dispatch produced no extra motion. In a separate simulator study, three early releases with recovery disabled led directly to help. Three fixed regrasp trials reached a local recheck, adding 14.24 seconds to the median elapsed time. The two groups stopped at different points. We still need independent judgments of the garment and complete tasks to learn whether recovery reduces supervision or improves the final fold.

## 2 Refined design

### Logical structure

![Logical structure before and after Part II](logical.svg)

The main separation concerns who owns a decision. The gateway authenticates a session and translates a request. The engine serializes changes to a task, its authority and the device stop state. A detector processes a phase and a vector. The execution port resolves a frozen proposal reference and reports observations or acknowledgements. A reviewer can add a quality verdict without reopening the task.

The design uses three independent state variables. For example, a task may be TERMINATED while its stop is still UNCONFIRMED. An operator reading that result has no authority to move the device. A late acknowledgement cannot change the terminal outcome. A successful recovery can be followed by a poor fold, so it is recorded independently.

### Authorization and interruption

![Two dispatch branches for one accepted recovery](sequence.svg)

A new control generation revokes the old command stream. A recovery attempt is charged at durable acceptance, including cases in which a subsequent pause prevents dispatch. The next control iteration handles stop requests before ordinary work. It writes a preparation event and rechecks the current task, authority, budget, generation and frame age. A failed write triggers the independent halt path. One bounded motion can be outstanding at a time.

A pause can also arrive while an order waits in the adapter queue. We now send the stop before polling that queue. The software adapter must identify the cancelled command both in its acknowledgement and in the rest samples. If dispatch is uncertain, the controller cannot repeat the action. Restart seals the interrupted task and requires fresh rest evidence.

### Technology and deployment

![Implemented reference deployment and missing simulator connection](deployment.svg)

An Edge session sent requests through a local HTTP gateway to a single controller backed by SQLite. A separate process scored features. In the joined software test, the execution adapter queued each motion until its next poll. The controller acquired fresh rest evidence before exposing the first running state, avoiding a generation change that had invalidated fast pause requests. The live simulator path still requires a verified stopping barrier and comparable clocks.

| Decision | Alternative considered | Basis and cost |
|---|---|---|
| ADR-A3-01 · Single task writer | Let the gateway and recovery script both update state | One writer establishes the order of pause, termination and scoring. The adapter must guarantee bounded send and poll calls. |
| ADR-A3-02 · SQLite journal and a second write | Treat acceptance as permission to send later | The write-failure test exposed an unwanted order. The additional commit adds measured latency and leaves a residual uncertainty across process boundaries. |
| ADR-A3-03 · Registered detector with pinned context | Embed one algorithm name in the coordinator | Two different methods share the same authorization path. Each method still needs a frozen calibration, encoder, score direction and phase mapping. |
| ADR-A3-04 · Isolated scorer and event-driven wake | Let the worker thread finish late | A separate process can be stopped. Starting it on demand increased tail latency, so the service overlaps startup with the initial device checks. |
| ADR-A3-05 · Explicit diagnostic evidence | Let privileged geometry silently settle disagreements | The frame 989 disagreement motivates conservative handling. Additional requests for assistance are a possible cost to measure in P3 and P4. |
| ADR-A3-06 · Fixed diagnostic recovery | Deploy an unverified learned ranker | We can exercise the full authorization loop while preserving the probability requirement for a later calibrated model. |

### Changes since Part II

| Part II evidence or limitation | Part III refinement | Affected requirement and remaining check |
|---|---|---|
| A scripted demonstration left task ownership implicit | Separate request, accepted task, device stop and action authority | FR01–FR09, T01–T07. Verify at the real execution boundary. |
| The historical B refresh took 3.078 wall seconds while simulation advanced 0.250 seconds | Preserve the original request across fresh captures and renewed stop evidence | DR04–DR05, NFR05–06. Measure the end-to-end device clocks. |
| Method substitution retained a fixed identity check | Admit a separately calibrated implementation at assembly time | NFR03, T16. Repeat with actual gateway and adapter. |
| Geometric continuation depended on hidden simulator state | Keep diagnostic and observable inputs separate. A conflict vetoes continuation. | DR02, AI01, AI05. Blind comparison remains open. |
| Partial records could be mistaken for whole-task success | Keep immutable task outcome and separate quality, assistance and trial accounting | FR10–FR11, AI02–03, T08–T09 and T17. Obtain independent quality evidence. |

These refinements preserve the original SRS thresholds. The diagnostic profile is narrower than the acceptance target. No change to the agreed product requirements is implied by a passing component test. The proposed OBSERVE message and stage profile still require joint confirmation.

## 3 Prototype and PoC

[Repository and tested code](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/6a2c790788ba7b6944c9bdacfb1a7b313a45a760) · [Reproduction instructions](run.md) · [Interface sample](handoff-B.json)

From the repository root, use Python 3.9 or later. The local exercise needs only the standard library.

```powershell
python -m a3.run
python -m a3.run --case B --out runs/course-B
python -m unittest discover -s tests/a3_core -v
```

The six cases exercise normal operation, recovery, missing evidence, failed return of control, incomplete evaluation and late feedback. In a clean export with third-party packages disabled, all six ran and the [100 core tests](regression.json) passed on Python 3.9, 3.12 and 3.13. We reopened the case B database and recovered 98 events for the same task. The 17-message interface sample selects the key exchanges and omits repeated samples. A stored record can be inspected without creating a device. There is no deployed service or trial account. Replaying raw images also requires the privately held source archives and weights. The system has no live hardware path, approved learned recovery model, provider billing integration or verified browser-to-simulator run.

In a [separate checkout](integration.md), the gateway and execution adapter were tested with the main controller. Three Edge runs covered start rejection, pause and termination, local recovery, a missing stop measurement and a rejected return of control. In the last case, the user had to take control again. The final record retained the intervention. [Recorded outcomes](joint-results.json) describe software behavior. No household participated.

## 4 PoC evaluation

| Question and controls | Evidence | Effect on the design |
|---|---|---|
| P1. Can authorization be revoked after acceptance? Replay the same accepted commands in a read-only counterfactual and a recording device. | [Ten scenarios](p1.json) yielded 3 excess entries versus 0 excess sends. [Four clock challenges](p1-stale.json) yielded one recovery only when the alert persisted and evidence was refreshed. | Retain the second check and require an execution-side barrier. These cases cannot estimate a failure probability. |
| P2. Can a second detector affect the result? Hold the encoder, frame order, phase, history and generation constant. Fit on one trajectory and calibrate on four others. | [Historical comparison](p2-replay.json) gave one disagreement among 128 complete windows. Both first alerted at 7.033334 simulated seconds on B. [Frame 989](p2-conflict.json) produced distinct controller states. | Retain a registered, phase-specific interface. The two recordings do not establish comparative accuracy. |
| P3. Can observable evidence support continuation without simulated material points? | In six early-release windows, the geometric reference indicated a hold while the observable channel blocked continuation. All three post-regrasp checks remained unknown to that channel. Independent labels are pending. | Keep the conservative refusal and track the extra assistance it may require. |
| P4. Does recovery reduce supervision while preserving quality? Pair recovery-off and fixed recovery under normal and sleeve-release conditions. | [Twelve local runs](p4-diagnostic.json) matched the planned order. Early release led to help at a median 20.95 s without recovery or to recheck at 35.19 s with fixed recovery. The [paired pilot](p4-pilot-gap.json) has 0/12 eligible runs and the [formal comparison](t17-formal-gap.json) has 0/180. | The 14.24 s gap includes reset and ends at different steps. We cannot estimate time saved, avoided help or final quality. Verify initial states and follow both policies to completion. |

A separate [timing run](t18.json) measured 128 synthetic policy decisions on one Windows CPU using an asynchronous worker and full SQLite synchronization. Six decisions were unusable, including three consecutive timeouts. The median and 95th percentile were 5.13 and 29.04 ms. The paired polling run had a 47.58 ms 95th percentile, while an earlier polling run reached 18.18 ms. The spread precludes a general speed claim. The latest observed timeout in the event-driven run exceeded the two-second deadline by 11.93 ms. No expired result authorized motion. A running thread could still consume resources after its output had expired.

The service now runs scoring in a separate process. At 1.90 seconds the input is already too old to authorize motion. The supervisor uses the remaining 100 ms to stop the scorer and check that it has exited. Starting on the [first call](t18-cold.json) raised the 95th percentile to 224.66 ms. Overlapping startup with device checks produced 81.69, 54.10 and 32.17 ms across [three runs](evaluation.md). We retain this arrangement and report its variability.

A [separate run](t18-rms.json) used the registered distance method with repeated vectors from 14 historical images. Of 292 scoring requests, 164 initialized windows. The other 128 included six failures and had a 95th percentile of 7.21 ms. Across all five isolated runs, the supervisor confirmed all 15 forced exits within two seconds. The last confirmation took 1.922 seconds. These measurements exclude online encoding and transport. Device stopping and deadline behavior under simulator load remain open.

## 6 Agentic development reflection

Codex inspected the prior contracts and proposed a Python control loop with isolated scoring and a recording adapter. The first harness made common behavior easy to exercise. It also exposed a blind spot. Successful command logging after a send did not tell us what happened if write access disappeared just before that send.

The next test waited for a durable recovery acceptance and enabled SQLite's actual query-only mode. The original [failure trace](p1-before.json) contains a recovery followed by a halt. The expected dispatch count was zero. We added a durable preparation step and moved the final freshness and authority checks after that write. The [retest](p1-after.json) shows a halt without a recovery, while the accepted attempt remains charged. A separate test terminates the controller process immediately after acceptance and reopens the journal twice. Both openings show the same interruption record and no repeated movement.

The harness itself needed review. A budget test initially expected 0.35 seconds of residual motion. The simulation had also advanced by 0.10 seconds before termination, with that update still awaiting delivery. The test now accounts for both intervals. A coarse monotonic timer also hid scheduler jitter. Repeating the experiment with both participants on the same high-resolution clock exposed the delay. We then tested a separate scoring process under delay, child failure and pause. The exit times and startup penalty informed our final choice.

A third failure came from the test itself. After the controller stopped a queued command correctly, a test still expected a stage mismatch caused by the original unintended movement. We separated queue cancellation from an intentionally incorrect resume observation in a local review copy.

The checks cover software behavior and recorded data. They cannot assess a first-time user's interpretation, verify an SDK's stopping behavior or supply missing ground truth. Personal contributions, independent reviews and the team's classroom feedback remain to be confirmed before submission.
