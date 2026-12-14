"""Build redacted per-trial records, blinded RGB inputs and an offline annotated A/B/C cut."""
import argparse
import csv
from pathlib import Path
import random
import subprocess
from statistics import median

from PIL import Image, ImageDraw, ImageFont

from .analyze import inspect_trial, read, save, sha


def rows(batch):
    for f in sorted(batch.glob("*/trial.json")):
        trial = inspect_trial(f.parent)
        checks = {w["phase"]:w for w in trial["windows"]}
        key = checks.get("hold",{})
        result = checks.get("verify",{})
        yield dict(block_id=trial["block_id"], seed=trial["seed"], method=trial["method"],
                   condition=trial["condition"], trial_id=trial["trial_id"],
                   decision=trial.get("decision","ABORT"), segment=trial["outcome"],
                   hold_geometry=key.get("reference"), visible=key.get("observable"),
                   recheck_geometry=result.get("reference"), dispatch=trial["dispatch_count"],
                   after_check=trial["after_check"], sim_s=round(trial["sim_duration_s"],3),
                   wall_s=round(trial["wall_duration_s"],3), reset_s=round(trial["reset_settle_s"],3),
                   quality=trial["quality"], eligible=trial["eligible"])


def index(batch, out):
    table = list(rows(batch))
    with (out/"trials.csv").open("w", newline="",encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=table[0].keys())
        writer.writeheader()
        writer.writerows(table)
    pilot = [t for t in table if t["block_id"].startswith("P")]
    for c in ("normal","left_release"):
        for method in ("none","fixed"):
            group = [t for t in pilot if (t["method"],t["condition"])==(method,c)]
            print(c,method,len(group),[x["segment"] for x in group])
            if group:
                print("median wall,sim,reset",*[median(t[k] for t in group) for k in ("wall_s","sim_s","reset_s")])
    return table


def sheets(batch, out):
    windows = []
    for f in sorted(batch.glob("*/trial.json")):
        t = inspect_trial(f.parent)
        for w in t["windows"]:
            if w["phase"] != "closed" and w["valid_rgb"]==len(w["ids"]):
                windows.append((f.parent, t["trial_id"], w))
    random.Random(23).shuffle(windows)
    blind = out/"blind"
    blind.mkdir()
    key = {}
    with (blind/"review.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["窗口","持有 / 未持有 / 不确定","不确定帧","可见依据","复核人及日期"])
        for i,(folder,tid,w) in enumerate(windows):
            code = "W%03d"%(i+1)
            im = Image.new("RGB",(960,360))
            for j,k in enumerate(w["ids"]):
                im.paste(Image.open(folder/(k+".png")),(240*(j%4),180*(j//4)))
            im.save(blind/(code+".png"))
            key[code] = dict(trial_id=tid,phase=w["phase"],ids=w["ids"])
            writer.writerow([code,"","","",""])
    save(out/"key.json",key)


def clip(batch, out, ffmpeg, font):
    data = [
        ("A","lifted","抬起左袖","左手从脚本指定的抓点抬升。","关节、RGB 与材料点分别记录。"),
        ("A","legal_release","计划释放","到达转移点后按计划松手。","该窗口不进入持有失败统计。"),
        ("B","hold","提前开手","手指回到张开位置，触发复查。","几何仍显示靠近，接触情况未知。"),
        ("B","preflight","重抓前检","另取八次观测，确认手仍张开。","脚本仅尝试一次固定重抓。"),
        ("B","verify","重抓后复检","材料片再次靠近指尖。","缺少接触真值，局部结果待盲判。"),
        ("C","hold","输入不可用","在持有阶段注入模型不可用信号。","请求协助后新增派发为零。")]
    fonts = {s:ImageFont.truetype(str(font),s) for s in (18,21,24,30,40)}
    video = out/"A3-ABC.mp4"
    writer = subprocess.Popen([str(ffmpeg),"-v","error","-n","-f","rawvideo","-pix_fmt","rgb24",
        "-s","1280x720","-r","10","-i","-","-an","-c:v","libx264","-threads","2","-crf","16",
        "-pix_fmt","yuv420p","-movflags","+faststart",str(video)],stdin=subprocess.PIPE)
    record = []
    for i,(case,phase,title,one,two) in enumerate(data):
        folder = batch/(case+"-fixed")
        trial = read(folder/"trial.json")
        frames = [r for r in read(folder/"visible.json") if r["phase"]==phase]
        assert len(frames)==8 and all(x["rgb_valid"] for x in frames)
        if case=="C":
            assert trial["decision"]=="INPUT_UNAVAILABLE" and trial["dispatch_count_at_check"]==trial["dispatch_count"]
        record.append(dict(trial=trial["trial_id"],phase=phase,start_video_s=i*3.2,
                           original_ids=[r["id"] for r in frames],sim_s=[r["sim_s"] for r in frames]))
        for j,f in enumerate(frames):
            im = Image.new("RGB",(1280,720),"#102438")
            d = ImageDraw.Draw(im)
            def label(x,y,msg,size=24,color="#F3F7FA"):
                d.text((x,y),msg,font=fonts[size],fill=color)
            label(48,32,"GROUP 03     /     ASSIGNMENT 3                                  ISAAC SIM 4.5     /     2026.12.14",21,"#80DBD3")
            d.line((48,88,1232,88),fill="#3F586E",width=2)
            frame = Image.open(folder/(f["id"]+".png"))
            im.paste(frame.resize((640,480), Image.Resampling.LANCZOS),(48,122))
            label(744,128,case+"    /    左袖局部诊断",24,"#80DBD3")
            label(744,183,title,40)
            label(744,285,one)
            label(744,334,two)
            label(744,440,"试次   "+trial["trial_id"][:12],21,"#C1D4E2")
            label(744,484,"仿真 %.3f 秒     ·     采样 %d / 8"%(f["sim_s"],j+1),21,"#C1D4E2")
            label(744,529,"观测   "+f["id"][:12],21,"#C1D4E2")
            label(48,630,"离线实测窗口节选    /    每次读帧展示 0.4 秒，约 1/8 倍仿真速度    /    全衣质量未评估",21)
            d.rectangle((48,690,1232,695),fill="#3F586E")
            d.rectangle((48,690,48+int((i*8+j+1)*1184/48),695),fill="#80DBD3")
            writer.stdin.write(im.tobytes()*4)
    writer.stdin.close()
    assert writer.wait()==0
    save(out/"A3-ABC.json",dict(source="simulation",sha256=sha(video),segments=record))


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    for flag in ("batch","out","font","ffmpeg"):
        parser.add_argument("--"+flag,type=Path,required=flag in ("batch","out"))
    args=parser.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    if args.ffmpeg:
        clip(args.batch,args.out,args.ffmpeg,args.font)
    else:
        index(args.batch,args.out)
        sheets(args.batch,args.out)
