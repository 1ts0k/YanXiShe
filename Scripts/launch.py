import os
import sys
import time
import webbrowser
from threading import Thread
from urllib.request import urlopen

import uvicorn

from Backend.store import BASE, root


def main():
    url = "http://127.0.0.1:8765"
    marker = root() / "Database" / "stop.request"
    if "--stop" in sys.argv:
        with urlopen(url + "/api/state", timeout=5) as resp:
            import json

            if json.load(resp).get("root") != str(root()):
                raise SystemExit("当前服务的数据目录不同")
        marker.touch()
        return
    try:
        import json

        with urlopen(url + "/api/state", timeout=2) as resp:
            if json.load(resp).get("root") != str(root()):
                raise SystemExit("端口 8765 已被另一服务或数据目录占用")
        webbrowser.open(url)
        return
    except OSError:
        pass
    if not (BASE / "Frontend/dist/index.html").is_file():
        raise SystemExit("请先运行安装脚本")
    server = uvicorn.Server(
        uvicorn.Config("Backend.app:app", host="127.0.0.1", port=8765, access_log=False)
    )
    marker.unlink(missing_ok=True)

    def watch():
        while not server.started:
            time.sleep(0.2)
        if not os.getenv("STUDY_NO_OPEN"):
            webbrowser.open(url)
        while not server.should_exit:
            if marker.exists():
                marker.unlink()
                server.should_exit = True
            time.sleep(0.4)

    Thread(target=watch, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
