# Workstation results for the Assignment 3 report

## 2. Deployment

![Single-workstation deployment and control boundaries](deployment.svg)

Edge sends household requests over loopback HTTP. The gateway authenticates the session. The Engine authorizes each motion and keeps a SQLite event log. The scoring process has a two-second deadline. A private Windows named pipe connects the application to Isaac Sim 4.5, the sole writer of motion targets. Each connection uses 12 clock probes on the same workstation.

Two simulation profiles have separate capability checks. The original left-sleeve diagnostic starts with a prepared grasp. The [whole-garment profile](whole-1218/README.md) starts above one flat TCLC_018 shirt. Simulated wrist pads fold the left sleeve, the right sleeve and then the hem. The gateway serves the current camera and the task video from local files. The generic probe and manual adjustment remain disabled on the workstation.

## 3. Household interface

The [18 December handoff](final-b6ec7f5/README.md) covers the new home screen, preparation, live camera, task history and video download. Returning home preserved the running task and its pause and stop controls. An isolated camera interruption produced a warning and then recovered on the same task. The software D exercise rejected the first return and immediately revoked adjustment rights. The second return passed after a new takeover and adjustment.

## 4. Evidence and limits

Revision `b6ec7f5` ran eight automated sleeve cases and a separate operator run of A, C and B. Zhang started, terminated, opened and downloaded each task. The three recordings matched the local files byte for byte. Automated playback of the same files covered seeking and full screen. The operator run produced 104 events and 13 confirmed stop windows with 130 samples. The longest confirmation took 537.781 ms. B passed one local geometric recheck. All three whole-garment fields remained unassessed.

Two separate whole-garment runs on that revision passed the release, rest and landmark checks in both A and B. Both C tasks blocked motion. The highest cuff error across the four completed folds was 6.32% of initial width. These results describe the pinned simulated shirt only.

The 18 December automated runs link the browser, both arms, release checks, measured rest, replay and quality to a single task per scene. B drops a lifted cuff and permits one local regrasp. C has no usable contact input and blocks the first motion. The outline must meet both limits for one simulation second. A separate review uses 25 mesh samples spanning two simulation seconds after confirmed rest. It can report a failed fold even when the sequence finished. Missing evidence leaves quality unassessed. The [results](whole-1218/README.md) rely on simulated contact and known material points. They provide no evidence of hardware performance.

Three runs of A, C and B on `fac5ef2` used the same shirt and starting pose. All six completed folds met the measurement criteria. The lowest outline intersection over union was 91.30% and the largest cuff error was 6.89% of the initial width. All three C tasks remained unassessed. The longest of 33 confirmed stop windows took 333.010 ms. These repetitions do not estimate performance on unseen clothing.

Zhang operated the browser and Isaac workstation on [revision `66151f2`](joint-66151f2/README.md). After a pipe closed at the end of A, he restarted from A in a fresh directory. The complete A, C and B run recorded 104 replay events and 13 confirmed stop windows with 171 samples across 68 channels. The maximum time to confirm rest was 432.077 ms. C dispatched no motion. B recovered once and passed a local geometric check. All three tasks ended after a request for assistance. Both the result and replay screens showed whole-garment quality as unassessed.

[Eight browser-driven tasks](live-1217-c350396.json) ran on revision `c350396`. The normal task lifted and released the sleeve. Missing input prevented dispatch. Early opening triggered one fixed recovery before the geometric check and release. Interrupting recovery stopped the motion after step 25 of 58. The system confirmed rest after 366.513 ms and kept the recovery unconfirmed. Disconnecting during a lift failed the task. Reconnecting permitted a new stop check only.

Across 32 confirmed windows, 505 samples covered 60 joint speeds and eight changes in fingertip separation. The longest time from accepting a stop request to confirming rest was 457.312 ms. Withholding samples in a separate test produced a timeout and retained the lock. These checks establish behavior for this workload. All eight tasks kept whole-garment quality unassessed. [Review files](live-1217-c350396.zip) allow an independent numerical check with `python -S -m tools.simulation.a3.review_live`.

A [clean checkout of `bf17687`](delivery-bf17687.json) repeated all eight checks. The 32 valid stop windows contained 298 samples. With 2,776 MiB of GPU memory free at startup, interrupting recovery after step 5 took 885.309 ms to confirm rest. The 1 s limit stayed in force. Both backup videos dropped frames in the default browser configuration. Edge software decoding played all 432 frames offline without drops. Classroom projection still requires a separate check.

The [clean checkout of the selected revision `66151f2`](delivery-66151f2.json) passed all 11 automated checks. Its eight new simulator tasks yielded 33 acknowledgements and 32 confirmed windows with 415 samples. The longest confirmation took 473.975 ms. The remaining stop deliberately lacked samples and timed out with the lock held. Edge software decoding again played both offline videos without dropped frames. This run is separate from the three operator trials.

## 5. Production plan

| Step | Owner and estimate | Evidence required to proceed |
|---|---|---|
| Verify the three interfaces together | Zhang runs the workstation and browser independently. Ma reviews the records offline. Hu investigates any interface issues. Allow 1–2 person-days for follow-up. | Run A, C and B on the same revision. Match every request, trial, grant, dispatch and stop. Verify that individually expiring the order, image or stop proof prevents the first motion. Record the operator and the reviewer separately. |
| Rehearse the selected revision | Ma selects the commit. Zhang verifies a clean checkout. Hu checks source labels and backup playback. | Repeat browser, simulator and offline checks after a revision change. Rehearse the fallback on the classroom projector. |
| Review the whole-garment simulation | Zhang retains the automated runs. Ma checks motion and rest. Hu checks the quality display. | Match both sleeves and the hem, outline, release, rest, task video and 25 landmark samples at 12 Hz within each task. Keep the original sleeve runs separate. |
| Validate sensing and quality | Zhang prepares unseen garments and seeds. Hu freezes labels before unblinding. Ma fixes thresholds and denominators. Allow 5–8 person-days excluding procurement. | Test occlusion, an empty grasp and residual contact. Separate direct and simplified contact models. Require calibrated independent sensing before hardware trials. |
| Assess hardware and household use | Estimate after supervised laboratory trials. | Require an independent stop mechanism, controller-level deadlines, a calibrated time base and evidence that first-time users understand when they can intervene. |

## 7. Technical risks

| Risk | Control and residual uncertainty |
|---|---|
| Sampling stalls during startup | One additional run had a 33.711 ms gap, exceeding the 20 ms limit. The system kept start disabled. A serial rerun passed without changing thresholds. Keep an offline recording ready and verify the actual device status separately. |
| The feedback pipe closes between cases | In the [first attempt](joint-66151f2/first-attempt.json), the feedback writer failed after A had stopped and the operator had returned from replay. A separate pipe test reproduced the write error when the reader closed before the last feedback arrived. The original message type is unknown. Preserve the incomplete run and repeat all three cases in a new directory. The selected runtime still has this risk. |
| An order expires while the device restores gains | After constructing the action, read the clock again. Take the earliest expiry of the order, image and applicable stop proof, then reserve 2 ms. If late, lock, brake, consume the grant and report failure. Controlled-clock tests cover separate expiries and replay after interruption. One [automated rehearsal](aborted-rehearsal-bf17687.json) stopped at A after the rest evidence expired twice. The device dispatched no motion. Hardware needs its own enforceable deadline. |
| Acknowledgement arrives while the arm is moving | Require the same stop identity, generation, last dispatch, empty queue, inactive segment, barrier and measured velocities. Keep the lock if evidence is absent after one second. |
| A nearby sleeve is mistaken for a secure grasp | Of 45 expected-hold windows, the [reviewer](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/8124e324a096ea13daf49a631e6acf72a30ff9d3/docs/assignment-3/evidence/hu/review-1216/README.md#L9-L92) classified 28 as held, 11 as not held and 6 as uncertain. The initial counts were 31, 11 and 3. Occlusion in all eight frames moved W008, W020 and W022 to uncertain. The reviewer knew the planned actions. Keep seven planned releases separate and use geometry only for diagnostics. |
| A stop is attributed to another request or runs from different revisions are combined | Match each stop to the task, trigger, acknowledgement, rest evidence and final views. Check the selected commit against the profile inventory of 13 files for the sleeve diagnostic or 33 for the whole garment. |
| Fabric shifts after both arms stop | Hold the final arm targets for three simulation seconds before checking the outline. Measure material points separately after confirmed rest. Preserve failures and repeat across garment types and loads. |
| Results are transferred across incompatible experiments | Direct contact met the quality threshold in 0/12 trials and simplified grasping in 9/12. Contact and trajectories changed together. Neither batch supplies a whole-garment success rate for the online system. |
| A reconnect replays an old action or the classroom device stalls | Require a new authorization and valid stop evidence. A failed task stays failed. Preheat the workstation and test the projector. If the display is unresponsive for ten seconds, switch to labeled offline footage while retaining the device lock. |
