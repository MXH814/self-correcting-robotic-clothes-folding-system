"""Double-click entry point for the local household demonstration."""

import argparse
import json
import os
import sys
from http.client import HTTPConnection, HTTPException
from threading import Thread
from time import monotonic, sleep

HOST, PORT = "127.0.0.1", 8030
BASE = f"http://{HOST}:{PORT}/"


def current():
    conn = HTTPConnection(HOST, PORT, timeout=2)
    try:
        conn.request("GET", "/studio")
        r = conn.getresponse()
        if r.status != 200:
            return None
        obj = json.loads(r.read(4096))
        if (
            isinstance(obj, dict)
            and {"nonce", "version", "phase", "available", "warm", "current"} <= obj.keys()
        ):
            return obj
    except (OSError, HTTPException, ValueError):
        return None
    finally:
        conn.close()


def available():
    return current() is not None


def prepare_window(status):
    if status.get("linked") and status["phase"] in ("warming", "resetting", "active"):
        print("Isaac 展示窗口正在启动或已经就绪，可用 Alt + Tab 切换。")
        return 0
    if not status.get("available"):
        print("请先等待本次任务结束并确认停稳。当前任务不会被中断。")
        return 2
    conn = HTTPConnection(HOST, PORT, timeout=5)
    try:
        body = json.dumps({"nonce": status["nonce"], "version": status["version"]}).encode()
        conn.request(
            "POST",
            "/studio/present",
            body,
            {"Origin": BASE.rstrip("/"), "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        response.read()
        if response.status in (200, 202):
            print("正在准备 Isaac 展示窗口。")
            return 0
    except (OSError, HTTPException):
        pass
    finally:
        conn.close()
    print("现有服务暂时无法打开联动窗口，请确认当前任务是否已结束。")
    return 1


def show_link(target):
    try:
        os.startfile(target)
    except OSError:
        print("请手动打开", target)


def on_start(target):
    deadline = monotonic() + 18
    while monotonic() < deadline:
        if available():
            show_link(target)
            return
        sleep(0.2)


def launch(case=None, *, open_page=True, present=False):
    target = BASE + ("#" + case if case else "")
    for k in ("MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMEXPR_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ[k] = "1"
    os.environ["MKL_CBWR"] = "COMPATIBLE"
    status = current()
    if present:
        open_page = False
        print("联动演示，先看 Isaac 里的双臂和上衣，再点 Open Home 进入家庭端。")
        print("仅在家庭端点击「开始折叠」才会执行任务。", BASE)
    if status:
        if present:
            return prepare_window(status)
        print("叠好已在运行", target)
        if open_page:
            show_link(target)
        return 0
    from .studio_http import main

    if open_page:
        Thread(target=on_start, args=(target,), daemon=True).start()
    print("请保持本窗口打开。演示完毕后，先在场景页结束仿真，再按 Ctrl+C 关闭服务。")
    try:
        main(PORT, present=present)
    except OSError:
        status = current()
        if status:
            if present:
                return prepare_window(status)
            if open_page:
                show_link(target)
            return 0
        print("未能启动叠好。请确认本机端口 8030 可用。")
        return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--case", choices=("A", "B", "C"))
    parser.add_argument("--no-browser", action="store_true")
    mode.add_argument(
        "--present", action="store_true", help="Open the shared 3D preview first, with no fold command"
    )
    args = parser.parse_args()
    sys.exit(launch(args.case, open_page=not args.no_browser, present=args.present))
