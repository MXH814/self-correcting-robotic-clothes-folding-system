"""Build a classroom ZIP from one tested revision and the two original release videos."""
import argparse
import hashlib
import io
import json
import subprocess
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
REVISION = "bbdeb4780e59739958c218f51440e5df82dbb9ab"
EVIDENCE = "docs/assignment-3/evidence/"
SLIDES = EVIDENCE + "hu/Group3_A3_Demo.pptx"
RELEASE = EVIDENCE + "zhang/handoff-1216.json"
HISTORY = "docs/research/zhangmingbo/pre-abc-evidence-20261109/Z3/Z3_ABC真实检测与恢复.mp4"
INPUTS = ("a3", "prototypes/a3", "research_tools/__init__.py", "research_tools/diagnostics.py",
          "research_tools/recovery_gate.py", EVIDENCE + "ma/check_contract.py", HISTORY, SLIDES, RELEASE)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def collect(media):
    # Export the tested runtime and slides from Git, without copying private run directories.
    raw = subprocess.check_output(["git", "archive", "--format=zip", REVISION, "--", *INPUTS], cwd=ROOT)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        data = {p.filename: archive.read(p) for p in archive.infolist() if not p.is_dir()}
    release = json.loads(data.pop(RELEASE))["files"]
    data["Group3_A3_Demo.pptx"] = data.pop(SLIDES)
    for name in ("A3-ABC.mp4", "A3-P4-IPC.mp4"):
        path = media / ("03-" + name)
        blob = path.read_bytes()
        row = release["03_课堂离线备份/" + name]
        if len(blob) != row["bytes"] or digest(blob) != row["sha256"]:
            raise ValueError("Release video mismatch: " + name)
        data[path.name] = blob
    clip = json.loads((HERE / "software-cd.json").read_text(encoding="utf-8"))
    video = (HERE / "Group3_A3_Software_CD.mp4").read_bytes()
    if clip["revision"] != REVISION or clip["sha256"] != digest(video):
        raise ValueError("Software demo mismatch")
    data["Group3_A3_Software_CD.mp4"] = video
    data["Group3_A3_Ma_Review.html"] = (HERE / "Group3_A3_Ma_Review.html").read_bytes()
    data["start.py"] = (HERE / "classroom.py").read_text(encoding="utf-8").encode("utf-8")
    data["先读我.txt"] = ("\ufeff" + (HERE / "classroom.txt").read_text(encoding="utf-8")).encode("utf-8")
    manifest = dict(revision=REVISION, source="synthetic", evaluation_eligible=False,
                    files={name: digest(blob) for name, blob in sorted(data.items())})
    data["manifest.json"] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return data


def build(media, output):
    data = collect(media)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x") as archive:
        for name, blob in sorted(data.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 16, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, blob)
    with zipfile.ZipFile(output) as archive:
        if len(archive.namelist()) != len(data) or any(archive.read(k) != v for k, v in data.items()):
            raise OSError("ZIP verification failed")
    print(len(data), "files", digest(output.read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, required=True, help="Directory with original 03-A3-*.mp4 files")
    parser.add_argument("--out", type=Path, required=True, help="New ZIP path")
    args = parser.parse_args()
    build(args.media, args.out)
