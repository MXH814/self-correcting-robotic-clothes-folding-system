"""Frozen T07 experiment in the existing TCLC_018 scene. No product motion."""
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter as clock
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))

from a3.adapter.rest import SIDES, TIPS, StopPort
from a3.core.detectors import fixture_detector
from a3.core.guards import Profile
from a3.core.ledger import Ledger
from a3.core.runtime import Runtime
from a3.core.state import Task

PLAN = (("left","close"), ("left","open"), ("right","close"), ("right","open"),
        ("left","close"), ("left","open"), ("right","close"), ("right","open"))


def save(path, data):
    path.write_text(json.dumps(data, allow_nan=False, separators=(",",":")), encoding="utf8")


def measure(env, robot, out, ipc=False, live=None, before_step=None, cached_templates=None):
    import numpy as np
    from pxr import UsdGeom
    from isaacsim.core.utils.types import ArticulationAction

    world = env.world
    arms = dict(zip(SIDES,(robot.dexleft, robot.dexright)))
    views = {s:a._articulation_view for s,a in arms.items()}
    phys = {s:v._physics_view for s,v in views.items()}
    names = [list(a.dof_names) for a in arms.values()]
    indices = {s:[v.body_names.index(tip) for tip in TIPS] for s,v in views.items()}
    kinds = {s:v.get_dof_types().ravel().tolist() for s,v in phys.items()}
    if any(t != [0]*30 for t in kinds.values()) or UsdGeom.GetStageMetersPerUnit(world.stage)!=1:
        raise RuntimeError("UNSUPPORTED_CHANNEL_PROFILE")

    def step(render=False):
        old = world.current_time_step_index
        if before_step is not None:
            before_step()
        world.step(render=render)  # rest sampling always uses the default non-rendering step
        if world.current_time_step_index != old+1:
            raise RuntimeError("NO_NEW_PHYSICS_STEP")

    def targets():
        return {s:v.get_dof_position_targets().ravel().copy() for s,v in phys.items()}

    def matches(expected):
        return all(np.array_equal(expected[s], value) for s,value in targets().items())

    def sample():
        begin = clock()
        step()
        data = dict(begin_s=begin, sim_s=float(world.current_time),
                    step=int(world.current_time_step_index),step_fetched=True,targets_match=matches(expected))
        for s,v in phys.items():
            xyz = v.get_link_transforms().reshape(-1,7)[indices[s],:3]
            data[s] = dict(q_rad_s=v.get_dof_velocities().ravel().tolist(),tips_m=xyz.tolist())
        data["wall_s"] = clock()
        return data

    # Capture the two original upstream postures before starting any timed trial.
    templates = cached_templates
    if templates is None:
        templates = {}
        for posture in ("close","open"):
            robot.set_both_hand_state(posture,posture)
            templates[posture] = targets()
        for _ in range(55):
            step()
    expected = targets()
    def stop_drive(order):
        # Replace the in-flight target, never set actual positions/velocities or pause physics.
        result = dict(begin_s=clock(),stop_id=order["stop_request_id"],targets={})
        if port.last is not None:
            for s in SIDES:
                q = phys[s].get_dof_positions().ravel().copy()
                expected[s] = q
                result["targets"][s] = q.tolist()
                arms[s].apply_action(ArticulationAction(joint_positions=q))
            step()
            if not matches(expected):
                raise RuntimeError("BRAKE_READBACK_FAILED")
        result.update(end_s=clock(),step=int(world.current_time_step_index))
        return result

    port = StopPort(names,clock,lambda:float(world.current_time),stop_drive)
    ledger = Ledger()
    files = ("a3/adapter/rest.py","tools/simulation/a3/rest_scene.py","a3/core/guards.py",
             "a3/core/runtime.py","tools/simulation/a3/workstation.py")
    profile = dict(plan=PLAN, joint_names=names, dof_types=kinds, tips=TIPS,
                   targets={k:{s:v.tolist() for s,v in t.items()} for k,t in templates.items()},
                   caps=port.capabilities(),dt=world.get_physics_dt(),
                   source_sha256={k:hashlib.sha256((ROOT/k).read_bytes()).hexdigest() for k in files})
    if live:
        ledger.close()
        live(port, profile, sample, step, expected, matches, arms, phys, templates)
        return
    if ipc:
        from ipc_device import run_device
        for rel in ("a3/adapter/ipc.py", "tools/simulation/a3/ipc_device.py", "tools/simulation/a3/ipc_core.py"):
            profile["source_sha256"][rel] = hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()

        def execute(action):
            side = action["side"]
            expected[side] = templates[action["pose"]][side].copy()
            action["dispatch"] = clock()
            arms[side].apply_action(ArticulationAction(joint_positions=expected[side].copy()))
            step()
            action["completed"] = clock()
            action["step"] = int(world.current_time_step_index)
            action["pre_halt_peak_rad_s"] = float(np.abs(phys[side].get_dof_velocities()).max())
            return matches(expected)

        ledger.close()
        run_device(port, profile, out, sample, execute)
        return
    save(out/"frozen.json", profile)
    # The real task manager's stop path only. No detector or autonomous actions run.
    core = Runtime(port,port.capabilities(),Profile(),fixture_detector(),clock,None,ledger,"simulation",0)
    results = []

    def collect(label, action):
        order = port.order
        record = dict(label=label,order=order,action=action,brake=port.brake,cancelled=port.cancelled,
                      messages=[],dispatches_before=len(port.dispatches))
        while core.halt:
            for msg in port.poll(0):
                received = clock()
                core.feedback(msg)
                record["messages"].append(dict(received=received,accepted_end=clock(),
                                               stop=core.stop,message=msg))
            core.watchdog()
            if core.halt:
                port.observe(sample())
        record.update(stop=core.stop,rows=port.rows,dispatches_after=len(port.dispatches),
                      proof=core.proof,finish=clock())
        save(out/(label+".json"),record)
        elapsed = record["finish"] - order["accepted_at"]
        print("T07",label,core.stop,round(elapsed,4),len(port.rows),flush=True)
        results.append(dict(label=label,stop=core.stop,wall_s=elapsed))
        save(out/"summary.json",results)
        if core.stop!="CONFIRMED" or core.proof!=order["stop_request_id"]:
            raise RuntimeError("REST_NOT_CONFIRMED")

    collect("00-boot",None)
    for i,(side,pose) in enumerate(PLAN,1):
        label = f"{i:02}-{side}-{pose}"
        task = uuid4().hex
        command = uuid4().hex
        core.t = Task(task_id=task, owner="stop-lab", state="RUNNING",authority="AUTO")
        port.arm_trial(core.proof,command)
        core.proof = None
        core.stop = "NOT_REQUESTED"
        action = dict(command_id=command,side=side,pose=pose,received=clock(),
                      generation=core.generation,task_id=task)
        expected[side] = templates[pose][side].copy()

        def dispatch():
            action["dispatch"] = clock()
            arms[side].apply_action(ArticulationAction(joint_positions=expected[side].copy()))
            step()
            action["completed"] = clock()
            action["step"] = int(world.current_time_step_index)
            action["pre_halt_peak_rad_s"] = float(np.abs(phys[side].get_dof_velocities()).max())
            return matches(expected)

        port.dispatch_one(dispatch)
        core.last_command = command
        port.queue.append("cancel-"+command)
        core._pause("T07_REQUEST")
        collect(label,action)
        core._transition("TERMINATED","END_OF_STOP_TRIAL")
        core.log("TRIAL_ENDED")
    # Explicit link loss after a terminal task. Rest messages while lost cannot reopen it.
    prior = results[-1]["label"]
    old = json.loads((out/(prior+".json")).read_text())["messages"][-1]["message"]
    core.feedback(dict(old,event="FAULT"))
    core.feedback(old)
    rejected = False
    try:
        port.arm_trial(old["stop_request_id"],"late-replay")
    except ValueError:
        rejected = True
    if not rejected:
        raise RuntimeError("OLD_PERMIT_REUSED")
    save(out/"connection.json",dict(state=core.t.state,stop=core.stop,lost=core.lost,
         allowed=core.allowed(),locked=port.locked,dispatches=len(port.dispatches),old_permit_rejected=rejected))
    if core.t.state!="TERMINATED" or not core.lost or core.stop!="UNCONFIRMED" or core.allowed():
        raise RuntimeError("LINK_REOPENED")
    save(out/"events.json", [json.loads(r[0]) for r in ledger.db.execute("SELECT body FROM events ORDER BY cursor")])
    ledger.close()
