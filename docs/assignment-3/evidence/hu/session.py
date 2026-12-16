"""Local facilitator launcher. Only the household view is opened, one fresh case at a time."""
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from a3.gateway.__main__ import FakeEngine
from a3.gateway.server import Gateway


def run(case):
    with FakeEngine(case) as engine, Gateway(engine) as server:
        engine.start()
        worker = threading.Thread(target=server.serve_forever, args=(.1,), daemon=True)
        worker.start()
        try:
            key = next(k for k, (role, _) in server.keys.items() if role == "HOUSEHOLD")
            if not webbrowser.open_new_tab(server.origin + "/#" + key):
                raise RuntimeError("无法打开默认浏览器，请按 run.md 手动启动。")
            input(f"场景 {case} 已打开。操作完成后关闭该标签页，再回此窗口按回车结束此场景。")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    print("仅供主持人使用。先征得同意，用新浏览器会话，不展示本终端。按 Ctrl+C 退出。")
    try:
        for case in "BCD":
            input(f"准备好后按回车打开场景 {case}。")
            run(case)
        print("请导出匿名记录。下一位参与者请重新运行。")
    except (KeyboardInterrupt, EOFError):
        print("\n已结束。")
