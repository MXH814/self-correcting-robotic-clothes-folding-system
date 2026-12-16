"""Render a local 24 s classroom backup from P4 RGB and independent IPC timings."""
import argparse
from pathlib import Path
import subprocess
import json
import hashlib

from PIL import Image, ImageDraw, ImageFont


def load(file):
    return json.loads(file.read_text(encoding="utf8"))


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def build(args):
    ipc = load(args.evidence/"ipc.json")
    runs = load(args.evidence/"p4-runs.json")
    trials = {(r["block_id"], r["method"]):r for r in runs}
    slow = max(ipc["trials"][1:],key=lambda r:r["elapsed_ms"])
    args.out.mkdir(parents=True)
    movie = args.out/"A3-P4-IPC.mp4"
    fonts = {s:ImageFont.truetype(str(args.font),s) for s in (18,20,22,24,26,28,32,38,42)}
    ink,light,green,amber = "#f2f7fc","#bdcfdb","#7ee5cf","#ffc475"
    records = []

    def base(section, title):
        nonlocal canvas, pen
        canvas = Image.new("RGB",(1280,720),"#102438")
        pen = ImageDraw.Draw(canvas)
        text(48,28,section,20,green)
        text(48,70,title,38)
        pen.line((48,135,1232,135),fill="#405b72",width=2)

    def text(x,y,s,size=24,color=None):
        if x+fonts[size].getlength(s)>1240:
            raise ValueError(s)
        pen.text((x,y),s,font=fonts[size],fill=color or ink)

    def image(trial, name, x):
        tid = trial["trial_id"]
        folder = args.batch/tid
        data = load(folder/"trial.json")
        png = folder/(name+".png")
        if sha(folder/"trial.json") != trial["run_sha256"] or sha(png)!=data["files"][png.name]:
            raise ValueError("source mismatch")
        row = next(e for e in data["events"] if e.get("frame")==name)
        canvas.paste(Image.open(png).resize((520,390),Image.Resampling.LANCZOS),(x,206))
        text(x,608,"%s    /    %.3f 仿真秒    /    %s"%(tid[:12],row["sim_s"],name),18,light)
        return dict(trial_id=tid,frame=name,sim_s=row["sim_s"],sha256=sha(png))

    canvas = pen = None
    with subprocess.Popen([str(args.ffmpeg),"-v","error","-n","-f","rawvideo","-pix_fmt","rgb24",
            "-s","1280x720","-r","10","-i","-","-an","-c:v","libx264","-threads","2","-crf","16",
            "-pix_fmt","yuv420p","-movflags","+faststart",str(movie)],stdin=subprocess.PIPE) as enc:
        def emit(footer, refs):
            text(48,658,footer,22,green)
            start = len(records)*3
            pen.rectangle((48,700,48+(len(records)+1)*148,704),fill=green)
            records.append(dict(start_video_s=start, end_video_s=start+3, sources=refs))
            frame = canvas.tobytes()
            for _ in range(30):
                enc.stdin.write(frame)
        a,b,c = trials["P01","none"],trials["P02","none"],trials["P02","fixed"]
        if len(trials) != 12 or b["reason"] != "HELP" or c["attempts"] != 1:
            raise ValueError("Unexpected pilot, review captions before producing the video")
        pairs = [
            ("同一件衣物，两条袖子",a,"before","左袖抬起",a,"sleeve_1","右袖动作后"),
            ("下摆翻折之后，再看整件终态",a,"sleeve_1","翻折前",a,"end_24","终态窗口末帧"),
            ("左袖提前开手，同一起点的两条路径",b,"hold","关闭恢复",c,"hold","固定重抓"),
            ("手指重新闭合，仍要检查衣物",c,"preflight","重抓前检",c,"verify","重抓后复检"),
            ("求助与走完脚本是两个不同的终点",b,"end_24","关闭恢复 · 求助后停止",c,"end_24","固定重抓 · 终态待独立评判")]
        for title,left,f1,lbl1,right,f2,lbl2 in pairs:
            base("01   /   P4     ·     ISAAC SIM 4.5     ·     TCLC_018     ·     2026.12.16",title)
            text(66,158,lbl1,26)
            text(674,158,lbl2,26)
            refs = [image(left,f1,66),image(right,f2,674)]
            emit("离线实测静帧   ·   每组展示 3 秒，时间有跳切   ·   画面不能单独证明抓稳或整件质量",refs)
        times = ipc["trials"][1:]
        base("02   /   T07     ·     独立跨进程停车试验     ·     2026.12.16","从核心接受停止到确认停稳")
        for i,r in enumerate(times):
            y = 159+57*i
            text(58,y,"%02d    %s手 %s"%(i+1,"左" if i%4<2 else "右","闭合" if i%2==0 else "张开"),22)
            pen.rectangle((266,y+7,1026,y+23),fill="#28445a")
            pen.rectangle((266,y+7,266+.76*r["elapsed_ms"],y+23),fill=amber if r==slow else green)
            text(1050,y,"%.3f ms"%r["elapsed_ms"],22)
        pen.line((1026,150,1026,605),fill=amber,width=2)
        text(918,608,"1000 ms",20,amber)
        emit("8 次运动中停车   ·   重复和旧代命令新增派发均为 0   ·   本页按实测日志绘制",[r["proof_id"] for r in times])
        base("02   /   T07     ·     以最慢一次为例","回执之后，系统还要等速度证据")
        elapsed = slow["elapsed_ms"]
        for i,(title,value,body) in enumerate([
                ("收到停止回执","%.2f ms"%((slow["ack_s"]-slow["accepted_s"])*1000),"已清除待发指令，核心仍保持 STOPPING"),
                ("通过连续测量","%d 个样本"%slow["n"],"覆盖 60 个关节和 8 个开度速度，间隔最多 %.3f ms"%slow["max_gap_ms"]),
                ("核心确认停稳","%.3f ms"%elapsed,"任务保持暂停，控制权为空，仍需单独授权")]):
            y=178+145*i
            text(54,y,title,28,green)
            text(394,y,value,32,amber)
            text(394,y+54,body,24,light)
        emit("时间为实际经过时间   ·   此处使用固定手势试验，与整件折叠分开计量",[slow["proof_id"]])
        base("03   /   结论与边界","这轮结果能说明什么")
        for i,(title,body) in enumerate([
                ("6 对先导试次","同一块共享起点和条件，比较关闭恢复与一次固定重抓。"),
                ("整件质量待评","走完动作不会自动计为自主成功。人工判断仍需独立完成。"),
                ("隔离仿真通过","已测跨进程固定动作的停稳。网页接管和实体设备仍待验证。")]):
            y=191+135*i
            text(54,y,title,28,green)
            text(380,y,body,24)
        emit("第三组    /    张茗博    ·    离线记录    ·    试次号与停稳证明见随片索引",[])
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError("ENCODE_FAILED")
    (args.out/"A3-P4-IPC.json").write_text(json.dumps(dict(source="simulation", sha256=sha(movie),
        segments=records),indent=2)+"\n",encoding="utf8")


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    for option in ("evidence","batch","ffmpeg","font","out"):
        parser.add_argument("--"+option,type=Path,required=True)
    build(parser.parse_args())
