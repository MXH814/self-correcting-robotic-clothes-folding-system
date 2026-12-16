"""Read-only intake of the December workstation bundles. Never launches Isaac.

Use the producer's raw-mesh and velocity verifiers, then independently reconcile
the clocks, journal identities, trial bindings and exact published inputs.
"""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from .assembly import capability_id
from .detectors import identity
from .guards import Profile, capabilities_error, rest_error
from .replay import read, require

EVIDENCE = Path(__file__).resolve().parents[2] / "docs/assignment-3/evidence"
ZHANG = EVIDENCE / "zhang"
MA = EVIDENCE / "ma"
BATCHES = {
    "direct": ("04-ma-p4-raw.zip", "p4-full03", ZHANG),
    "pad": ("07-ma-pad-raw.zip", "p4-pad02", ZHANG / "pad"),
}
IPC = "05-ma-ipc-stop.zip"
# This is an offline evidence anchor. It must never be used to enable execution.
LAB_SHA = "500f18f8592141f53694245f56b5d237818bbb8b6bd6233dec9f31b080ba3aad"


def unpack(archive, folder):
    """Only read the three immutable release files, into a new temporary directory."""
    name = archive.name
    if name == BATCHES["pad"][0]:
        spec = read(ZHANG / "pad/downloads.json")[name]
    else:
        names = read(ZHANG / "release-1216.json")["downloads"]
        (alias,) = (key for key, url in names.items() if url.rsplit("/", 1)[1] == name)
        spec = read(ZHANG / "handoff-1216.json")["files"][alias]
    with archive.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        require(
            stream.tell() == spec["bytes"] and digest.hexdigest() == spec["sha256"], "RELEASE_DIGEST " + name
        )
        stream.seek(0)
        with ZipFile(stream) as z:
            entries = z.read("SHA256SUMS.txt").decode("utf-8-sig").splitlines()
            sums = {path: sha for sha, path in (row.split("  ", 1) for row in entries)}
            require(
                len(entries) == len(sums) == len(z.namelist()) - 1
                and set(sums) == set(z.namelist()) - {"SHA256SUMS.txt"},
                "PACKAGE_INDEX",
            )
            for path, sha in sums.items():
                target = (folder / path).resolve()
                require(folder.resolve() in target.parents, "PACKAGE_PATH")
                data = z.read(path)
                require(hashlib.sha256(data).hexdigest() == sha, "MEMBER_DIGEST " + path)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as f:
                    f.write(data)
    return {"sha256": spec["sha256"], "bytes": spec["bytes"], "members": len(sums)}


def clock_bound(probes):
    """NTP-style interval intersection. Raw QPC values are used without correction."""
    require(len(probes) == 12 and all(0 <= a <= b <= c for a, b, c in probes), "CLOCK_PROBES")
    lo = max(b - c for a, b, c in probes)
    hi = min(b - a for a, b, c in probes)
    require(-0.002 <= lo <= 0 <= hi <= 0.002, "CLOCK_DOMAIN")
    return max(-lo, hi)


def lab_profile(caps):
    require(
        caps.get("mode") == "isolated_stop_lab"
        and capability_id(caps) == LAB_SHA
        and caps.get("adapter_version") == "isaac-ipc-rest/1",
        "LAB_PROFILE_CHANGED",
    )
    require(
        capabilities_error(caps, Profile(), "simulation") == "INVALID_CAPABILITIES",
        "LAB_MUST_NOT_ADMIT_ONLINE",
    )


def trace(core, device, caps, previous_seq):
    halt, messages = core["order"], core["messages"]
    require(
        halt == device["order"]
        and halt["device_session"] == caps["device_session"]
        and halt["operation"] == "HALT"
        and core["proof"] == halt["stop_request_id"],
        "HALT_BINDING",
    )
    error = clock_bound(core["sync"]["probes"])
    require(error == core["sync"]["error_s"], "CLOCK_BOUND")
    first, last = messages[0], messages[-1]
    require(
        first["message"]["event"] == "HALT_ACK"
        and last["message"]["event"] == "REST_SAMPLES"
        and first["message"]["stop_request_id"] == halt["stop_request_id"]
        and last["stop"] == core["stop"] == "CONFIRMED",
        "ACK_IS_NOT_PROOF",
    )
    require(
        halt["accepted_at"] <= device["halt_received"] - error
        and device["halt_received"] + error <= first["received"],
        "HALT_TRANSPORT",
    )
    previous_time = halt["accepted_at"]
    for row in messages:
        msg = row["message"]
        previous_seq += 1
        require(
            msg["sequence_no"] == previous_seq
            and all(
                msg[k] == halt[k]
                for k in (
                    "task_id",
                    "device_session",
                    "control_generation",
                    "command_id",
                    "source",
                    "schema_version",
                )
            ),
            "FEEDBACK_BINDING",
        )
        require(previous_time <= row["received"] <= row["accepted_end"], "RECEIVE_ORDER")
        if row is not last:
            require(row["stop"] == "STOPPING", "PREMATURE_REST")
        previous_time = row["accepted_end"]
    proof = last["message"]
    reason = rest_error(proof, halt, caps, previous_time)
    require(reason is None, reason)
    samples = proof["samples"]
    require(
        samples[0]["wall_s"] - error >= halt["accepted_at"]
        and samples[-1]["wall_s"] + error <= last["received"],
        "SAMPLE_CLOCK_MARGIN",
    )
    action = device["action"]
    if action:
        require(
            action["task_id"] == halt["task_id"]
            and action["command_id"] == halt["last_command_id"]
            and action["control_generation"] + 1 == halt["control_generation"]
            and action["sequence_no"] + 1 == halt["sequence_no"]
            and action["device_session"] == caps["device_session"]
            and action["received"] <= action["dispatch"] <= action["completed"]
            and action["completed"] + error <= halt["accepted_at"],
            "ACTION_BINDING",
        )
        require(
            device["dispatches_before"] == device["dispatches_after"] and len(device["cancelled"]) == 1,
            "POST_STOP_DISPATCH",
        )
    return previous_seq


def reconcile_ipc(folder):
    from tools.simulation.a3.verify_ipc import verify

    data = verify(folder)
    require(data == read(ZHANG / "ipc.json"), "IPC_MANIFEST")
    lab_profile(data["caps"])
    rows, seq = data["trials"], 0
    for i in range(len(rows)):
        seq = trace(
            read(folder / f"core-{i:02d}.json"), read(folder / f"device-{i:02d}.json"), data["caps"], seq
        )
    active = rows[1:]
    return {
        "profile": LAB_SHA,
        "session": data["caps"]["device_session"],
        "mode": data["caps"]["mode"],
        "online_allowed": False,
        "operations": data["caps"]["operations"],
        "stages": data["caps"]["stages"],
        "channels": len(data["caps"]["channels"]),
        "boot_ms": rows[0]["elapsed_ms"],
        "clock_probes": 12 * len(rows),
        "max_error_ms": round(max(r["error_bound_ms"] for r in rows), 6),
        "feedback_messages": seq,
        "confirmed_motion_stops": len(active),
        "cancelled": sum(len(r["cancelled"]) for r in active),
        "rejected": sum(len(r["rejected"]) for r in active),
        "elapsed_ms": [r["elapsed_ms"] for r in active],
        "median_ms": round(median(r["elapsed_ms"] for r in active), 4),
        "min_samples": min(r["n"] for r in active),
        "min_span_ms": min(r["span_ms"] for r in active),
        "max_gap_ms": max(r["max_gap_ms"] for r in active),
        "peak_rad_s": max(r["peak_rad_s"] for r in active),
        "peak_m_s": max(r["peak_m_s"] for r in active),
        "ack_ms": [round((r["ack_s"] - r["accepted_s"]) * 1000, 3) for r in active],
    }


def pilot_inputs(evidence):
    return {key: read(evidence / ("p4-" + key + ".json")) for key in ("plan", "runs", "checks", "precheck")}


def reconcile_batch(folder, evidence):
    from tools.simulation.a3.precheck import METRICS, screen
    from tools.simulation.a3.verify_paired import CHECK_FIELDS, matches, verify

    published = pilot_inputs(evidence)
    raw = verify(folder)
    for key, value in raw.items():
        fields = CHECK_FIELDS if key == "checks" else ()
        require(matches(value, published[key], fields), "P4_MISMATCH " + key)
    result = screen(folder, raw)
    require(matches(result, published["precheck"], METRICS), "P4_SCREEN")
    return {
        "published_sha256": identity(published),
        "plan": raw["runs"][0]["plan_sha256"],
        "raw_plan_file": result["plan_sha256"],
        "runs": len(raw["runs"]),
        "precheck_pass": result["passed"],
        "mode": result["model"],
    }


def audit(downloads):
    result = {"schema": "a3-workstation-intake/1", "bundles": {}, "pilots": {}}
    with TemporaryDirectory() as root:
        folder = Path(root) / "ipc"
        result["bundles"][IPC] = unpack(downloads / IPC, folder)
        result["stop_lab"] = reconcile_ipc(folder / "ipc01")
        for model, (archive, batch, evidence) in BATCHES.items():
            folder = Path(root) / model
            result["bundles"][archive] = unpack(downloads / archive, folder)
            result["pilots"][batch] = reconcile_batch(folder / batch, evidence)
    return result


def publish(parser, compute):
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path, help="Create a new JSON file")
    output.add_argument("--check", type=Path, help="Compare with an existing JSON file")
    args = parser.parse_args()
    result = compute(args)
    payload = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf8", newline="\n") as out:
            out.write(payload + "\n")
    else:
        require(
            payload
            == json.dumps(read(args.check), indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True),
            "RESULT_MISMATCH",
        )
    print("Verified", result["schema"], args.out or args.check)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("downloads", type=Path, help="Directory with complete 04, 05 and 07 ZIP archives")
    publish(cli, lambda args: audit(args.downloads))
