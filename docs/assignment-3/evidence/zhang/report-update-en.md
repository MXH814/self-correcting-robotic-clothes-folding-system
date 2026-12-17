# Workstation results for the Assignment 3 report

## 2. Deployment

![Single-workstation deployment and control boundaries](deployment.svg)

Edge sends household requests over loopback HTTP. The gateway authenticates the session. The Engine authorizes each motion and keeps a SQLite event log. The scoring process has a two-second deadline. A private Windows named pipe connects the application to Isaac Sim 4.5, the sole writer of motion targets. Each connection uses 12 clock probes on the same workstation.

Only the fixed left-sleeve profile is enabled for this diagnostic. It starts from a prepared grasp on one garment. The generic probe remains locked. The software demonstrations of manual adjustment and the separate whole-garment trials have their own identifiers and cannot establish a successful online fold.

## 4. Evidence and limits

[Eight browser-driven tasks](live-1217-c350396.json) ran on revision `c350396`. The normal task lifted and released the sleeve. Missing input prevented dispatch. Early opening triggered one fixed recovery before the geometric check and release. Interrupting recovery stopped the motion after step 25 of 58. The system confirmed rest after 366.513 ms and kept the recovery unconfirmed. Disconnecting during a lift failed the task. Reconnecting permitted a new stop check only.

Across 32 confirmed windows, 505 samples covered 60 joint speeds and eight changes in fingertip separation. The longest time from accepting a stop request to confirming rest was 457.312 ms. Withholding samples in a separate test produced a timeout and retained the lock. These checks establish behavior for this workload. All eight tasks kept whole-garment quality unassessed. [Review files](live-1217-c350396.zip) allow an independent numerical check with `python -S -m tools.simulation.a3.review_live`.

## 5. Production plan

| Step | Owner and estimate | Evidence required to proceed |
|---|---|---|
| Verify the three interfaces together | Zhang operates the workstation, Hu uses the browser and Ma checks the ledger. Allow 1–2 person-days for follow-up. | Run A, C and B on the same revision. Match every request, trial, grant, dispatch and stop. Verify that individually expiring the order, image or stop proof prevents the first motion. Record participant sign-off separately. |
| Rehearse the selected revision | Ma selects the commit. Zhang verifies a clean checkout. Hu checks source labels and backup playback. | Repeat browser, simulator and offline checks after a revision change. Rehearse the fallback on the classroom projector. |
| Extend the controlled simulation | Zhang and Ma estimate 3–5 person-days. | Verify both sleeves and the hem in one trial. Measure completion order, rest and eight landmarks on that trial. Preserve 21 samples at 10 Hz over at least two simulation seconds after settling. |
| Validate sensing and quality | Zhang prepares unseen garments and seeds. Hu freezes labels before unblinding. Ma fixes thresholds and denominators. Allow 5–8 person-days excluding procurement. | Test occlusion, an empty grasp and residual contact. Separate direct and simplified contact models. Require calibrated independent sensing before hardware trials. |
| Assess hardware and household use | Estimate after supervised laboratory trials. | Require an independent stop mechanism, controller-level deadlines, a calibrated time base and evidence that first-time users understand when they can intervene. |

## 7. Technical risks

| Risk | Control and residual uncertainty |
|---|---|
| An order expires while the device restores gains | After constructing the action, read the clock again. Take the earliest expiry of the order, image and applicable stop proof, then reserve 2 ms. If late, lock, brake, consume the grant and report failure. Controlled-clock tests cover separate expiries and replay after interruption. Hardware needs its own enforceable deadline. |
| Acknowledgement arrives while the arm is moving | Require the same stop identity, generation, last dispatch, empty queue, inactive segment, barrier and measured velocities. Keep the lock if evidence is absent after one second. |
| A nearby sleeve is mistaken for a secure grasp | Among 45 expected-hold windows, the body of [review 50550c4](https://github.com/MXH814/self-correcting-robotic-clothes-folding-system/blob/50550c4d9c35e822586ce66b80dd4a0ef60b268c/docs/assignment-3/evidence/hu/review-1216/README.md) reports 31 held, 11 not held and 3 uncertain. The closing table explicitly flags 6 uncertain, including W008, W020 and W022 marked held in the body. Keep both records pending clarification. Geometry remains diagnostic. |
| Results are transferred across incompatible experiments | Direct contact met the quality threshold in 0/12 trials and simplified grasping in 9/12. Contact and trajectories changed together. Neither batch supplies a whole-garment success rate for the online system. |
| A reconnect replays an old action or the classroom device stalls | Require a new authorization and valid stop evidence. A failed task stays failed. Preheat the workstation and test the projector. If the display is unresponsive for ten seconds, switch to labeled offline footage while retaining the device lock. |
