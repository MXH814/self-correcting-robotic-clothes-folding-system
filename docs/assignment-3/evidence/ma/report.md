# Self-Correcting Robotic Clothes Folding System

Group 3, Assignment 3. Integration draft for Sections 1–4 and 6, 16 December 2026.

## 1 Summary

A sleeve slips while a shirt is being folded. Should the machine try again, wait for help, or let someone move the garment? For a household user, the answer matters more than the detector score. A retry can save an interruption, but it can also leave the shirt badly folded. Our prototype explores this decision with two simulated arms, a fixed table and one shirt. We measure requests for help separately from the condition of the finished garment.

Part II connected an image detector, a scripted recovery and a check based on simulated cloth geometry. During one recovery, the simulation advanced a quarter of a second while more than three seconds passed on the workstation. The image that triggered the decision was already stale. We therefore gave one controller responsibility for action permission. It records the decision, lets a pause revoke pending work and checks the observation again immediately before dispatch.

This design changed the outcome of a storage failure. When we made the database read-only after accepting a recovery, an earlier version still sent one command. With a second durable check it sent none. The extra local transaction took a median of 2.20 milliseconds. In a separate experiment, we replaced the original detector with a feature-distance method without changing the authorization rules. The methods disagreed on one of 128 comparable windows. The disagreement exposed a case where the system needed to ask for assistance.

We used Codex to propose code, tests and experiment scripts. Checking the generated expectations against event logs exposed a test that treated a cancelled action as if it had moved the sleeve.

We also tested what a user should see after pressing Pause. In eight independent simulator stops, every acknowledgement arrived within 34 milliseconds. Confirming rest took between 817 and 859 milliseconds. The software interface keeps manual control locked until it receives its own evidence of rest. One first-time participant missed the brief acknowledgement and later identified it in the event history. We changed the wording of the startup check and made takeover and return easier to distinguish in replay.

Two whole-shirt pilots tested whether a fixed regrasp justified the extra time. In each pilot, all three early releases led to help when recovery was disabled. With recovery enabled, all three scripts finished without requesting help. The median additional time per pair was 33.75 seconds with direct contact and 35.84 seconds with simplified contact pads. No direct-contact regrasp passed the preliminary geometric check. All three pad regrasp trials passed it. Material and trajectory changes prevent us from attributing this difference to the pads alone.

The browser operates a software device. The simulator measurements come from separate runs. Independent quality judgments, an integrated stop record for each fold and further first-time observations are still needed to judge whether this system reduces supervision. Our next decision is whether observable contact evidence can support continuation when a camera view is ambiguous.

## 2 Refined design

![Logical separation of task decisions, sensing and execution](logical.svg)

A household request passes through the authenticated gateway. A single writer decides whether the request still applies to the current task. The detector supplies a score, the adapter reports what it actually dispatched, and a later review can add a quality judgment. No reviewer can restart a motion by editing a result.

#### Changes since Part II

| Earlier limitation | Design change | Evidence and remaining question |
|---|---|---|
| A script owned both detection and recovery. | Separate intent, permission and device feedback. | FR01–09. [Pause tests](joint-rc.json) cover queued software commands. A complete simulator task is still due. |
| A frame aged during an apparently short simulated step. | Bind a fresh capture to the same request and generation. | DR04–05. [Four refresh cases](p1-stale.json) distinguish a persistent alert from stale evidence. |
| Method identity was fixed. | Check the encoder, phase and calibration at assembly. | NFR03. [Two detectors](p2-replay.json) affect decisions. Accuracy needs unseen garments. |
| Geometry could settle a disputed grip. | Keep privileged material points outside the camera policy. | AI05. The [window comparison](../hu/handoff-1216/README.md) needs independent judgments. |
| A finished script could conceal an assisted or poor fold. | Separate outcome, help, intervention, local recovery, quality and autonomy. | FR10–11. A [failed handback](joint-rc.json) can precede completion with help. |

### When can an accepted action still be stopped?

![Two outcomes for the same accepted recovery](sequence.svg)

The controller charges one attempt when it records acceptance. A pause increments the control generation, invalidating earlier work even if a score later arrives. When an order is waiting inside the software adapter, the controller sends the stop before polling the queue. A cancelled order must be identified in the stop evidence. A missing receipt leaves the dispatch uncertain and prevents an automatic retry.

#### What an acknowledgement leaves unresolved

The [independent stopping experiment](workstation.json) ran the controller and simulator in separate processes. The controller accepted the first moving stop and received its acknowledgement 32.187 ms later. Only at 854.728 ms did it confirm an empty queue, no active segment, an installed barrier and a qualifying sample window. The software screen applies the same decision rule to its own samples.

| Stop check | Required | Observed across eight moving stops |
|---|---|---|
| Accepted to confirmed | At most 1 s | 817.291–858.701 ms |
| Window | At least 6 samples over 100 ms | At least 10 over 100.133 ms or more |
| Sampling interval | At most 20 ms | Maximum 12.422 ms |
| Absolute speed | Joints ≤0.01 rad/s, finger openings ≤0.005 m/s | At most 0.001352 rad/s and 0 m/s in accepted windows |

### Deployment and technology architecture

![The browser, stop experiment and whole-garment trials run separately](deployment.svg)

The gateway listens only on the local computer. The workstation study uses a private pipe and a shared Windows performance counter. The fold and stop experiments have independent identifiers.

![Data paths, storage and the boundary of the unconnected simulator port](technology.svg)

The software adapter and controller exchange versioned messages. Raw meshes and images stay outside the event journal. Reviewers compare the recorded hashes before joining a score to a trial.

### Decisions and trade-offs

The [interface contract](../../interfaces.md) fixes message meanings at both boundaries. Changing the scoring method should not change who may move the device. Replacing the execution environment requires evidence that its clock, stages and stopping behavior meet that contract.

| Decision | Alternative | Reason and cost |
|---|---|---|
| 01 Single task writer | Let the browser and recovery script both update state. | One order of events resolves simultaneous pause and recovery. A blocking device call could delay that writer, so the port must return promptly. |
| 02 Durable dispatch check | Treat acceptance as lasting permission. | An extra commit detects storage failure before sending. A database cannot undo external motion, so restart requires reconciliation. |
| 03 Registered detector | Branch on a method name inside the coordinator. | Both methods share the action policy. Each new method still needs versioned inputs, a score direction and phase calibration. |
| 04 Separate scorer | Discard late worker-thread output. | A process can be stopped and checked for exit. Starting it on demand increases tail latency. Startup now overlaps initial device checks. |
| 05 Explicit evidence source | Use simulator geometry whenever images are ambiguous. | The controller can disclose what a household camera cannot know. Conservative refusal may increase requests for help. |
| 06 One fixed retry | Deploy a learned recovery ranker now. | The fixed retry exposes the delay and quality cost. There is no calibrated probability of whole-task success for a learned alternative. |

#### Configuration and privacy

The [local maintenance contract](../../../../a3/core/maintenance.py) limits changes to idle software sessions with confirmed rest. A maintainer can tighten configured limits for future tasks. The previous task retains its version. Removing a historical software replay requires the owner, a one-use confirmation and a second dependency check. An evaluation protects its source. The journal retains deduplication receipts and an audit digest. The browser does not yet expose these two operations.

## 3 Prototype and PoC

The first demonstration runs from the [tested repository revision](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/tree/bbdeb4780e59739958c218f51440e5df82dbb9ab). It needs Python 3.9 or later and a local browser. Run the commands from the repository root. The first runs all six software cases, the second checks the HTTP contract and the third starts the interactive demonstration.

```powershell
python -S -m a3.run
python -S docs/assignment-3/evidence/ma/check_contract.py
python -m a3.run --serve --with-adapter --case D --db runs/show-D.sqlite3
```

Open the household link printed by the local server. Keep its session key private. Confirm preparation and start. Pause promptly, request help, take control, adjust and return. The first return fails. Take control again, adjust and return, then inspect the record. Stop the local server with Ctrl+C. Use a fresh database name for the next run.

| Case | Stimulus | Observable result |
|---|---|---|
| A | Normal software run | Three normal motions complete. A separate browser test pauses and terminates early. |
| B | Early release | One authorized recovery precedes three normal motions. Local hold and final quality are separate. |
| C | Missing evidence | No motion. Acknowledgement alone leaves takeover locked. A timeout ends the task. |
| D | Rejected return | Adjustment disappears immediately. The second intervention is recorded even if the task completes. |
| E | Later request for help | The earlier local recovery remains visible. Manual help rules out autonomous success. |
| F | Late feedback | A retired control generation cannot trigger another dispatch. |

#### What another team can reproduce

We verified all 761 tracked files in a [clean export](regression-rc.json). The full suite passed 389 tests, including 120 core tests. We ran the core suite on Python 3.9, 3.12 and 3.13. One separate offline package check also passed. The [browser log](joint-rc.json) covers A–D. Eight queue interruptions produced no extra dispatches, and 128 timing cases covered starts and resumes.

The [reproduction guide](run.md) gives separate commands for the standard library, browser automation, raw NumPy data and private historical RGB assets. The public [workstation archives](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/releases/tag/zhang-a3-workstation-20261216) support offline checks. We have no hosted trial service or web connection to a live robot.

## 4 PoC evaluation

#### P1. Can an accepted action outlive its permission?

We compared an acceptance-only count with observed software dispatches across [ten targeted cases](p1.json). The first count exceeded the expected number of actions by three. The guarded path matched the expected count in every case. This comparison identifies a race in a defined sequence. It cannot estimate the probability of an incident in a home.

| Test | Observation | Design consequence |
|---|---|---|
| Storage becomes read-only after acceptance. | [Before](p1-before.json), one recovery escaped. [After](p1-after.json), none did. Both consumed one attempt. | Persist dispatch preparation and check authority again. The median extra commit cost was 2.20 ms across 102 transactions. |
| An alert ages during a pause. | [3.078 seconds](p1-stale.json) elapsed while simulation advanced 0.250 seconds. Only a persistent alert with renewed evidence triggered recovery. | Use the capture clock for image age. Keep the original request identity when obtaining a new frame. |

#### P2. Can another detector change the decision?

We held the encoder, phase, history and action policy fixed. We fitted a feature centroid for each sleeve on one normal trajectory and calibrated distance thresholds on four others. We then compared the frozen RND-OE detector with root-mean-square feature distance on [two historical runs](p2-replay.json). Of 958 inputs, 148 supported scoring. After 20 warm-up observations, 128 decisions remained comparable.

| Detector on B | Main alerts | Preflight alerts | Score P95, ms |
|---|---:|---:|---:|
| RND-OE | 5 | 1 | 7.7651 |
| Phase distance | 6 | 1 | 0.0073 |

The scoring times exclude image encoding. Both methods first alerted at simulated time 7.033334 s. At [frame 989](p2-conflict.json), RND-OE scored 1.051602 against 1.206608. Distance scored 0.224238 against 0.222793. Only the latter exceeded its threshold. A nearby geometry observation indicated a hold. Replaying the five frames made the distance branch request assistance. Neither branch dispatched within those frames. One disagreement demonstrates a change in behavior. It cannot identify the more accurate detector.

#### T18. What happens when inference stalls?

[Cold process startup](t18-cold.json) raised decision P95 to 224.66 ms. Overlapping startup with device checks yielded 81.69, 54.10 and 32.17 ms across three runs. In [a separate distance run](t18-rms.json), 128 decisions after warm-up included six unavailable results and gave P95 of 7.21 ms. Across five process trials, all 15 injected timeouts ended within two seconds. These tests exclude live camera encoding and transport.

### What should make the user wait?

#### P3. Is a visible grip enough to continue?

The [masked set](../hu/handoff-1216/README.md) contains 52 windows from 15 trials. We separated seven planned releases. An AI-assisted visual pass classified 27 windows as apparent holds, 11 as apparent non-holds and seven as uncertain. The images show overlap and finger posture. They cannot establish contact force.

| Source | Continuations allowed among 11 apparent non-holds | Undecided among 27 apparent holds |
|---|---:|---:|
| Internal geometry | 11 | 0 |
| Image validity and finger readings | 0 | 27 |
| Missing input | 0 | 27 |

The mapping is provisional. An independent reader must freeze judgments before the original key is checked. Neighboring windows share trials, so the 11 disagreements cannot be counted as independent accidents. The observable rule avoids a disputed release at the cost of blocking many apparent holds. We will retain the wait state until a second view or a contact signal justifies continuation.

#### Does the stop signal arrive soon enough?

We [verified eight motion stops](integration.md) after a separate startup check. The raw archive yielded 108 clock probes and 59 ordered feedback messages. The worst clock uncertainty bound was 0.0935 ms. Each accepted window contained at least ten samples across 68 channels, spanned at least 100.133 ms and had no interval above 12.422 ms. All eight queued items were cancelled and 16 repeated or stale orders added no dispatches. The one-second target held for fixed movements. Disconnects and a full folding task still require separate tests.

#### Can a first-time user understand the difference?

[U01](../hu/feedback-1216/U01.md) started within two minutes, missed the brief acknowledgement and explained the locked controls after a screenshot prompt. [U02](../hu/feedback-1216/U02.md) had used the system previously and noticed an unclear preparation error on a narrow screen. We revised the error, startup explanation and replay event names. Both observations predate those edits.

| Browser measurement | Median, ms | P95, ms | Maximum, ms |
|---|---:|---:|---:|
| Click to acknowledgement | 13.6 | 16.0 | 17.6 |
| Click to matching display update | 45.1 | 47.0 | 47.6 |

The [100 automated interactions](../hu/timing.json) measure local response. They cannot establish comprehension. We still need another first-time participant and retests of both changes.

### P4. Does a fixed retry reduce the need for help?

We verified the [direct-contact](../zhang/workstation-1216.md) and [contact-pad](../zhang/pad/README.md) pilots separately. Each used one shirt and three seeds, 17, 23 and 41. We matched 9,844 starting vertices within each pair and varied policy order across blocks. We checked the injection order and recomputed the endpoint screen from 25 samples over two simulated seconds. Each row below retains all three scheduled trials, including requests for help.

| Contact | Condition | Retry | Help | Finished | Screen pass | Wall s | Sim s |
|---|---|---|---:|---:|---:|---:|---:|
| Direct | Normal | Off | 0 | 3 | 0 | 44.77 | 25.50 |
| Direct | Normal | Fixed | 0 | 3 | 0 | 45.33 | 25.50 |
| Direct | Release | Off | 3 | 0 | 0 | 16.39 | 6.18 |
| Direct | Release | Fixed | 0 | 3 | 0 | 50.00 | 28.73 |
| Pads | Normal | Off | 0 | 3 | 3 | 48.72 | 25.52 |
| Pads | Normal | Fixed | 0 | 3 | 3 | 52.05 | 25.52 |
| Pads | Release | Off | 3 | 0 | 0 | 19.52 | 10.18 |
| Pads | Release | Fixed | 0 | 3 | 3 | 55.14 | 28.87 |

Wall and simulation times are row medians in seconds. Wall time includes resetting and capture. Simulation time begins after settling. The scripts stopped when they requested help. No participant completed those trials. The screen checks candidate landmarks, motion and stage order. It cannot exclude every wrinkle or hidden intersection.

#### The cost of continuing

For each early-release pair, we subtracted the time with recovery off from the time with a fixed retry. The [median paired differences](p4-pilots.json) were +33.75 s for direct contact and +35.84 s for pads. The two processes took 526.10 and 586.40 wall seconds in total. They incurred no metered GPU charge. Local hardware, energy and human effort remain unpriced.

With direct contact, even the three retry scripts that finished failed the screen. With pads, all three passed. The largest sleeve error among the nine passing pad runs was about 0.07777 shirt widths against a limit of 0.08. Material properties and motion paths also changed, so we cannot isolate the effect of the pads.

All six regrasp checks left local hold unconfirmed. We have no independent final grades or same-run stopping proofs. The [two automated calculations](../hu/handoff-1216/README.md) agreed on all 24 screens. The autonomous success rate remains unavailable. No pilot contributes to the [180 planned formal trials](t17-formal-gap.json).

## 6 Agentic development reflection

We used OpenAI Codex to turn scenarios into executable checks, implement the controller and adapter, and build scripts for comparing event logs and meshes. For each question we specified what an external observer should be able to verify. We then compared the proposed code with request records, device feedback and stored outcomes. Three changes show how review altered the design.

#### A passing authorization test missed a storage failure

Ma’s first test checked that a recovery was accepted and debited once. It missed a second question. Could the system still record a dispatch at the moment of sending? We changed SQLite to read-only between those steps and counted outgoing orders at the software sink. One order escaped. Adding a second write and checking permission again prevented that send. We then killed a [controller subprocess](../../../../tests/a3_core/test_integrity.py) and reopened the journal twice. It retained one interruption record and sent no replacement motion.

#### An old expected result depended on a defect

In [Zhang’s device tests](../zhang/defense.md), a pause once let a queued movement change the active stage. After the controller began cancelling the command before polling, the old test waited for a mismatch that could no longer occur. We split the test into a zero-dispatch assertion and a deliberate wrong-stage observation during resume. The latter must leave the task paused without control authority. This preserves both checks without reintroducing motion.

#### A browser test blamed replay for an independent stop

[Hu’s initial browser check](../hu/report.md) treated any new adapter message as proof that replay had issued a command. A controller-only run reproduced the extra stop after a heartbeat expired. The revised test separately observes browser traffic, new motion and the controller’s own stop. This distinction lets the controller continue protecting the device during replay.

| Development stage | AI contribution | Check on the output |
|---|---|---|
| Prototyping | Proposed task and adapter fixtures | Compare event order with actual browser requests and [stored results](joint-rc.json). |
| Implementation | Drafted control logic and fault cases | Check both [dispatch counts](p1.json) and timing after a deliberately delayed response. |
| Experiments | Generated mesh checks and result tables | Recompute from [raw packages](workstation.json), retain failures and compare per-trial identifiers. |

#### What the test harness still misses

A fake clock makes interruption order reproducible. A shared high-resolution clock exposed scheduling delays that deterministic tests missed. Raw-data recomputation also caught the distinction between a script finishing and a garment meeting a quality threshold. We now reject mixed trial hashes and keep AI diagnostics out of the personal review column. These checks cannot establish a reader’s independence, resolve hidden cloth contact, or determine whether a user needs less supervision. Those claims need separate observations.
