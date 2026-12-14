"""Export the verified archived B camera track, an annotated cut and unlabeled review sheets."""
import argparse
import csv
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .analyze import HISTORY, read, sha, save


def render(args):
    path = HISTORY/"B"
    trace = read(path/"observation-trace.json")
    assert sha(args.archive) == trace["frame_archive"]["sha256"]
    frames = np.load(args.archive)["rgb"]
    obs = {o["frame_index"]:o for o in trace["observations"]}
    assert list(frames.shape) == trace["frame_archive"]["shape"]
    args.out.mkdir(parents=True)
    blind = args.out/"blind"
    blind.mkdir()
    mapping = []
    for code, first in (("Q17",163),("Q28",79),("Q46",175),("Q61",145),("Q85",59)):
        sheet = Image.new("RGB",(1600,480),"white")
        for i in range(5):
            frame = Image.fromarray(frames[first+i])
            sheet.paste(frame.resize((320,240)),(i*320,0))
            sheet.paste(frame.crop((218,183,538,423)),(i*320,240))
            mapping.append(dict(code=code, column=i+1, frame_index=first+i,
                                frame_id=obs[first+i]["rendering_frame"],
                                observation_ids=[r["observation_id"] for r in trace["observations"]
                                                 if r["frame_index"]==first+i]))
        sheet.save(blind/(code+".png"))
    with (blind/"review.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["编号","持有 / 未持有 / 不确定","遮挡列号","依据","审核者与日期"])
        w.writerows([[s["code"],"","","",""] for s in mapping if s["column"]==1])
    save(args.out/"key.json",dict(trial_id=trace["trial_id"],mapping=mapping))
    fonts = {s:ImageFont.truetype(str(args.font),s) for s in (17,19,22,25,30,36)}
    def writer(name,size,rate):
        return subprocess.Popen([str(args.ffmpeg),"-v","error","-n","-f","rawvideo","-pix_fmt","rgb24",
            "-s",size,"-r",str(rate),"-i","-","-an","-c:v","libx264","-threads","3","-crf","17",
            "-pix_fmt","yuv420p","-movflags","+faststart",str(args.out/name)],stdin=subprocess.PIPE)

    raw = writer("B-camera.mp4","640x480",20)
    cut = writer("B-brief.mp4","1280x720",10)
    slides = [
        (0,58,"01  /  正常抓取","左袖进入持有阶段",["画面右侧是机器人的左手。","先看抓取，再看衣袖能否随手抬起。"],"抓取与抬升"),
        (58,84,"02  /  意外松开","五次报告，一次偏差",["提前开手后出现五次连续告警。","系统刷新观测，再决定是否重抓。"],"告警帧 722 – 734"),
        (84,137,"03  /  固定重抓","只接受一次恢复",["脚本给出抓取目标。","五项操作共派发 61 条 SDK 指令。","动作结束后仍需复检。"],"局部恢复  ×  1"),
        (137,168,"04  /  持有复检","关闭几何会怎样？",["23 个窗口的几何参考均为持有。","相机报告 19 次正常、4 次未知。","手指闭合无法证实夹住了布料。"],"缺少独立持有证据时求助"),
        (168,189,"05  /  合法释放","按阶段解释松手",["这里是计划内释放。","这段画面不计入持有失败。"],"下一镜跳至试次末尾"),
        (520,len(frames),"06  /  末段节选","整件质量仍未评估",["缺少八个地标的完整质量证据。","本片仅说明历史试次的执行过程。","单次重抓无法证明成功率提升。"],"整件质量  NOT ASSESSED")]
    for frame in frames:
        raw.stdin.write(frame.tobytes())
    raw.stdin.close()
    assert raw.wait()==0
    for first,last,label,title,body,tag in slides:
        for k in range(first,last):
            frame = Image.fromarray(frames[k])
            im = Image.new("RGB",(1280,720),"#0D1C30")
            d = ImageDraw.Draw(im)
            def txt(x,y,t,s=22,c="white"):
                d.text((x,y),t,font=fonts[s],fill=c)
            txt(38,24,"GROUP 03     /     自主纠错型机器人叠衣系统",22,"#80DBD3")
            txt(770,24,"历史仿真回放   ·   2026-11-09   ·   非 A3 在线执行",19,"#E5CFA8")
            im.paste(frame.resize((768,576),Image.Resampling.LANCZOS),(38,79))
            txt(838,87,label,25,"#80DBD3")
            txt(838,146,title,36)
            for i,line in enumerate(body):
                txt(838,225+i*38,line,22,"#D6E0E9")
            d.rounded_rectangle((838,369,1239,431),10,"#193C4A")
            txt(856,382,tag,22,"#A2E9DC")
            txt(838,486,"试次 B    /    "+trace["trial_id"][:8],22,"#ABC0D7")
            txt(838,533,"RGB 帧  %04d     仿真时间  %.3f s"%(obs[k]["rendering_frame"],
               obs[k]["rendering_time_s"]),19)
            txt(838,577,"10 帧/秒   ·   约 0.5 倍仿真速度",19,"#ABC0D7")
            txt(838,613,"按采集顺序播放，省略中间折叠阶段",19,"#ABC0D7")
            d.rectangle((38,682,1239,687),fill="#203A51")
            d.rectangle((38,682,38+int(1201*(k if k<189 else 189+k-520)/222),687),fill="#66D5CA")
            cut.stdin.write(im.tobytes())
    cut.stdin.close()
    assert cut.wait()==0
    save(args.out/"source.json",dict(trial_id=trace["trial_id"],sha256=sha(args.archive),
         segments=slides,render_sim_s=[obs[i]["rendering_time_s"] for i in range(len(frames))],
         files={p.name:sha(p) for p in args.out.glob("*.mp4")},source="replay"))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("archive","font","ffmpeg","out"):
        p.add_argument("--"+arg,required=True,type=Path)
    render(p.parse_args())
