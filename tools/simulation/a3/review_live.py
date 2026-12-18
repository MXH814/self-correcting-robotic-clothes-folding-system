"""Offline review of web-check and web-joint evidence without camera frames or a database."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import zipfile

from .verify_live import CASES, index_rows, read_ledger, verify, verify_records
from .verify_rest import check, load

ROOT = Path(__file__).resolve().parents[3] / "docs/assignment-3/evidence/zhang"
INDEX = ROOT / "live-1217-c350396.json"
RAW = ("profile", "device", "transport")


def inventory(index):
    batch = index["launch"]["batch"]
    check(batch in ("web-check", "web-joint"), "unknown recording batch")
    names = CASES[:3] if batch == "web-joint" else CASES
    check(tuple(row["case"] for row in index["rows"]) == names, "wrong case inventory")
    return names


def browser_excerpt(browser):
    # Drop request payloads, bootstrap credentials and idempotency keys.
    excerpt = {key: browser[key] for key in ("name", "edge", "last", "views")}
    # Copy the recorder flags from the capture. They cannot identify a human operator.
    if "driver" in browser:
        check(browser["driver"] == "observer", "unexpected browser driver")
        excerpt["driver"] = browser["driver"]
    excerpt["replay"] = {k: browser["replay"][k] for k in ("task_id", "read_only", "count", "returned")
                         if k in browser["replay"]}
    excerpt["intents"] = [dict(action=i["action"], request_id=i["request_id"], task_id=i["task_id"])
                          for i in browser["intents"]]
    return excerpt


def export(root, index, target, revision=None):
    names = inventory(index)
    check(verify(root, revision)==index, "different private run")
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            folder = root/name
            for key in RAW:
                file = folder/(key+".json")
                archive.writestr(name+"/"+file.name, file.read_bytes())
            # Export event bodies and the terminal view. No SQLite file or user/session tables.
            for key, data in (("ledger", read_ledger(folder)),
                              ("browser", browser_excerpt(load(folder/"browser.json")))):
                archive.writestr(name+"/"+key+".json", json.dumps(data, allow_nan=False, separators=(",",":")))


def review(archive_path, index, revision=None):
    names = inventory(index)
    joint = index["launch"]["batch"] == "web-joint"
    rows = []
    with zipfile.ZipFile(archive_path) as archive:
        expected = [n+"/"+k+".json" for n in names for k in (*RAW, "ledger", "browser")]
        check(sorted(archive.namelist())==sorted(expected), "unexpected archive contents")
        for original in index["rows"]:
            name, files = original["case"], original["files"]
            data = {}
            for key in (*RAW, "ledger", "browser"):
                filename = key+".json"
                raw = archive.read(name+"/"+filename)
                if key in RAW:
                    check(sha256(raw).hexdigest()==files[filename], "raw hash "+name+"/"+filename)
                data[key] = json.loads(raw)
            # This copy can check the camera reference and age, but only the
            # workstation copy can check image bytes and the original database.
            cameras = {k for k in files if k.endswith(".png")}
            row = verify_records(name, photos=cameras, joint=joint, **data)
            rows.append(row)
    rows = index_rows(rows, index["launch"], revision)
    for row, original in zip(rows, index["rows"]):
        check(row=={k:v for k,v in original.items() if k!="files"}, "changed case "+row["case"])
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=INDEX)
    parser.add_argument("--archive", type=Path, default=INDEX.with_suffix(".zip"))
    parser.add_argument("--revision", help="expected full Git commit of the recording")
    parser.add_argument("--export", type=Path, help="private web-check or web-joint directory to redact")
    args = parser.parse_args()
    index = load(args.index)
    if args.export:
        export(args.export, index, args.archive, args.revision)
    results = review(args.archive, index, args.revision)
    print(index["launch"]["batch"], index["launch"]["commit"], "SHA-256", sha256(args.archive.read_bytes()).hexdigest())
    for r in results:
        print(r["case"], r["task"][:8], r["trial"][:8], r["state"], r["stop"],
              "dispatched", len(r["moves"]), "completed", sum(m["completed"] for m in r["moves"]))
    windows = [s for r in results for s in r["stops"] if "samples" in s]
    print(sum(len(r["stops"]) for r in results), "matched HALT_ACK messages,",
          len(results), "tasks with matching terminal views")
    print(len(windows), "confirmed windows,", sum(s["samples"] for s in windows),
          "samples,", max(s["confirmed_ms"] for s in windows), "ms max")
