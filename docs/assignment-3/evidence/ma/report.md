# Self-Correcting Robotic Clothes Folding System

Group 3 · Assignment 3 · Integration draft, 14 December 2026

These sections document the task controller and its experiments. The browser study, simulator measurements and presentation feedback are pending. The [artifact index](defense.md) tracks the other contributions.

## 1 Summary

When a sleeve slips from a gripper, a household user needs to know whether the folding system can recover, whether to wait and when intervention is safe. Our project studies how a controller should make those decisions while manipulating deformable clothing. We restrict the prototype to one shirt profile on a fixed table with two simulated arms. The intended benefit is less supervision during folding. Measuring that benefit requires both an intervention count and an independent check of the finished garment.

In Part II, a diagnostic demonstration connected RGB observations, a phase-specific anomaly detector, a scripted recovery and a geometric check inside the simulator. That workflow exposed an important design question. Even if a detector reports an unusual image, who decides whether an action may still run after the user has pressed Pause?

We built a task controller that owns permission to act. A software device supplies observations, command receipts and measured-rest fixtures. The controller records each accepted recovery before dispatch, invalidates older commands on a stop and checks permission again immediately before sending. A separate worker computes scores. The user can request a pause during scoring. Acknowledging a stop leaves manual controls locked until the controller receives evidence of rest and an empty queue. Task outcome, local recovery, assistance and final quality remain separate throughout replay.

Ten targeted fault scenarios tested that design. A counterfactual reader that counted every accepted order as a dispatch would have counted three extra actions. The guarded software device recorded zero excess actions. One development failure was especially informative. When storage became read-only between acceptance and dispatch, the first implementation sent one recovery before it detected the error. A second durable check reduced that count to zero on the same fault. Across 102 local file transactions, this extra step took a median of 2.20 milliseconds.

We also replayed two historical RGB trajectories through the original frozen detector and a distance-based alternative. Of 958 records, 148 supported feature scoring and 128 had complete detection windows. Both methods first raised an alert at the same simulated time. Their decisions differed once. At that frame, the alternative detector raised an alert while a simulator-only signal indicated a hold. In a controlled five-frame reconstruction, the controller requested assistance. An independent observer must still determine which interpretation best represents the garment.

These results establish that a change in detector can change a decision without changing the authorization rules. They also show why we need evidence at the device boundary. A software receipt cannot establish physical rest. The available records use one shirt instance, and the prototype has yet to establish a reduction in supervision or a reliable improvement in fold quality. Our next evaluation will connect the browser and simulator, measure stopping and compare paired runs with and without recovery. Independent quality reviews will determine whether any reduction in requests for help comes at the expense of the final fold.

## 2 Refined design

### Logical structure

![Logical structure before and after Part II](logical.svg)

The main separation concerns who owns a decision. The gateway authenticates a session and translates a request. The engine serializes changes to a task, its authority and the device stop state. A detector processes a phase and a vector. The execution port resolves a frozen proposal reference and reports observations or acknowledgements. A reviewer can add a quality verdict without reopening the task.

The design uses three independent state variables. For example, a task may be TERMINATED while its stop is still UNCONFIRMED. An operator reading that result has no authority to move the device. A late acknowledgement cannot change the terminal outcome. A successful recovery can be followed by a poor fold, so it is recorded independently.

### Authorization and interruption

![Two dispatch branches for one accepted recovery](sequence.svg)

A new control generation revokes the old command stream. A recovery attempt is charged at durable acceptance, including cases in which a subsequent pause prevents dispatch. The next control iteration handles stop requests before ordinary work. It writes a preparation event and rechecks the current task, authority, budget, generation and frame age. A failed write triggers the independent halt path. One bounded motion can be outstanding at a time.

An interruption after sending is inherently ambiguous. The external device may already have acted. The journal seals an interrupted task once, and startup requires a new halt proof. The adapter still has to enforce its generation barrier at execution, including for a command arriving for the first time after revocation. No claim of exactly-once physical motion follows from the database transaction.

### Technology and deployment

![Implemented reference deployment and missing simulator connection](deployment.svg)

One Python process owns the controller and an embedded SQLite journal. The local service starts a separate scoring process during boot checks. A supervisor isolates delays and can stop the scorer without waiting in the control loop. Requests and completed scores wake the writer. The deterministic test configuration can instead evaluate a score immediately on a controlled clock. Additional offline processes audit manifests, replay frozen RGB and count paired trials. The proposed local gateway and separately isolated simulator need integration measurements for device leases, queue cancellation, transport, startup and clock comparability.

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

[Repository and tested code](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/f23533e09b119ec3ee52304ecaebb2643dda3327) · [Reproduction instructions](run.md) · [Interface sample](handoff-B.json)

From the repository root, use Python 3.9 or later. The local exercise needs only the standard library.

```powershell
python -m a3.run
python -m a3.run --case B --out runs/course-B
python -m unittest discover -s tests/a3_core -v
```

The six cases exercise normal operation, recovery, missing evidence, failed return of control, incomplete evaluation and late feedback. In a clean export with third-party packages disabled, all six ran and the 70 core tests passed. We reopened the case B database and recovered 98 events for the same task. The 17-message interface sample selects the key exchanges and omits repeated samples. A stored record can be inspected without creating a device. There is no deployed service or trial account. Replaying raw images also requires the privately held source archives and weights. The system has no live hardware path, approved learned recovery model, provider billing integration or verified browser-to-simulator run.

## 4 PoC evaluation

| Question and controls | Evidence | Effect on the design |
|---|---|---|
| P1. Can authorization be revoked after acceptance? Replay the same accepted commands in a read-only counterfactual and a recording device. | [Ten scenarios](p1.json) yielded 3 excess entries versus 0 excess sends. [Four clock challenges](p1-stale.json) yielded one recovery only when the alert persisted and evidence was refreshed. | Retain the second check and require an execution-side barrier. These cases cannot estimate a failure probability. |
| P2. Can a second detector affect the result? Hold the encoder, frame order, phase, history and generation constant. Fit on one trajectory and calibrate on four others. | [Historical comparison](p2-replay.json) gave one disagreement among 128 complete windows. Both first alerted at 7.033334 simulated seconds on B. [Frame 989](p2-conflict.json) produced distinct controller states. | Retain a registered, phase-specific interface. The two recordings do not establish comparative accuracy. |
| P3. Can observable evidence support continuation without simulated material points? | A software conflict case is available. Matched observable windows, missing-input controls and independent blind labels are pending. | Keep the conservative refusal and track the extra assistance it may require. |
| P4. Does recovery reduce supervision while preserving quality? Pair recovery-off and fixed recovery under normal and sleeve-release conditions. | [Planned pilot](p4-pilot-gap.json) has 0 of 12 runs. [Formal comparison](t17-formal-gap.json) has 0 of 180. Both tables retain empty denominators. | Collect quality and cost alongside help rates. Keep failures before injection and only exclude independently reproduced environment errors. |

A separate [timing run](t18.json) measured 128 synthetic policy decisions on one Windows CPU using an asynchronous worker and full SQLite synchronization. Six decisions were unusable, including three consecutive timeouts. The median and 95th percentile were 5.13 and 29.04 ms. The paired polling run had a 47.58 ms 95th percentile, while an earlier polling run reached 18.18 ms. The spread precludes a general speed claim. The latest observed timeout in the event-driven run exceeded the two-second deadline by 11.93 ms. No expired result authorized motion. A running thread could still consume resources after its output had expired.

The service now runs scoring in a separate process. At 1.90 seconds the input is already too old to authorize motion. The supervisor uses the remaining 100 ms to stop the scorer and check that it has exited. Starting on the [first call](t18-cold.json) raised the 95th percentile to 224.66 ms. Overlapping startup with device checks produced 81.69, 54.10 and 32.17 ms across [three runs](evaluation.md). We retain this arrangement and report its variability.

A [separate run](t18-rms.json) used the registered distance method with repeated vectors from 14 historical images. Of 292 scoring requests, 164 initialized windows. The other 128 included six failures and had a 95th percentile of 7.21 ms. Across all five isolated runs, the supervisor confirmed all 15 forced exits within two seconds. The last confirmation took 1.922 seconds. These measurements exclude online encoding and transport. Device stopping and deadline behavior under simulator load remain open.

## 6 Agentic development reflection

Codex inspected the prior contracts and proposed a Python control loop with isolated scoring and a recording adapter. The first harness made common behavior easy to exercise. It also exposed a blind spot. Successful command logging after a send did not tell us what happened if write access disappeared just before that send.

The next test waited for a durable recovery acceptance and enabled SQLite's actual query-only mode. The original [failure trace](p1-before.json) contains a recovery followed by a halt. The expected dispatch count was zero. We added a durable preparation step and moved the final freshness and authority checks after that write. The [retest](p1-after.json) shows a halt without a recovery, while the accepted attempt remains charged. A separate test terminates the controller process immediately after acceptance and reopens the journal twice. Both openings show the same interruption record and no repeated movement.

The harness itself needed review. A budget test initially expected 0.35 seconds of residual motion. The simulation had also advanced by 0.10 seconds before termination, with that update still awaiting delivery. The test now accounts for both intervals. A coarse monotonic timer also hid scheduler jitter. Repeating the experiment with both participants on the same high-resolution clock exposed the delay. We then tested a separate scoring process under delay, child failure and pause. The exit times and startup penalty informed our final choice.

The checks cover software behavior and recorded data. They cannot assess a first-time user's interpretation, verify an SDK's stopping behavior or supply missing ground truth. Personal contributions, independent reviews and the team's classroom feedback remain to be confirmed before submission.
