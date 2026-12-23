"""Mac 상시 운영: 전원 연결 중 잠자기 방지, 로그인할 때 Docker 시작, 5분마다 서비스 점검과 알림, 하루 한 번 DB 백업.

사용: python3 infra/scripts/mac_service.py install | status | uninstall | check
install은 이 사용자의 LaunchAgent 두 개를 등록한다. 관리자 권한은 쓰지 않고 시스템 전원 설정도 바꾸지 않는다.
컨테이너는 Compose의 restart 정책이 되살린다. 사용자가 일부러 끈 서비스는 다시 켜지 않고 알리기만 한다.
기록은 ~/Library/Application Support/frontier-stock 아래에 있다. 비밀값은 읽거나 기록하지 않는다.
"""

import json
import os
import plistlib
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
HOME = Path.home() / "Library/Application Support/frontier-stock"
AGENTS = Path.home() / "Library/LaunchAgents"
KEEP_AWAKE, WATCH = "com.frontier-stock.keepawake", "com.frontier-stock.watch"
PORTS = {"core": 8001, "analytics": 8002, "memory": 8003}
WORKERS = ("core-worker", "analytics-worker", "analytics-outbox")
INTERVAL = 300
# 장과 수집이 없는 새벽에 백업한다. 그때 꺼져 있었으면 켜진 뒤 첫 점검에서 한다
BACKUP_HOUR = 4
KEEP_BACKUPS = 14
MIN_FREE_GB = 10


def run(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        return subprocess.CompletedProcess(args, 1, "", type(error).__name__)


def load_state() -> dict:
    try:
        return json.loads((HOME / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    temporary = HOME / "state.json.tmp"
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(HOME / "state.json")


def notify(message: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M} {message}", flush=True)
    # 문구를 인자로 넘겨 스크립트로 해석되지 않게 한다
    run("osascript", "-e", "on run argv", "-e", 'display notification (item 1 of argv) with title "Frontier Stock"',
        "-e", "end run", message)


def docker_ready(wait: int = 120) -> bool:
    """Docker가 꺼져 있으면 켜고 기다린다."""
    if run("docker", "info", timeout=20).returncode == 0:
        return True
    run("open", "-ga", "Docker")
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        time.sleep(5)
        if run("docker", "info", timeout=20).returncode == 0:
            return True
    return False


def service_ready(port: int) -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{port}/ready", timeout=5) as response:
            return response.status == 200
    except (URLError, OSError):
        return False


def find_problems() -> list[str]:
    problems = []
    waiting = dict(PORTS)
    # Docker를 막 켰으면 준비될 때까지 잠깐 기다린다
    for attempt in range(6):
        waiting = {name: port for name, port in waiting.items() if not service_ready(port)}
        if not waiting:
            break
        if attempt < 5:
            time.sleep(10)
    problems += [f"{name} 응답 없음" for name in waiting]
    running = run("docker", "compose", "ps", "--status", "running", "--services").stdout.split()
    problems += [f"{name} 꺼짐" for name in WORKERS if name not in running]
    if (free := shutil.disk_usage(ROOT).free / 1e9) < MIN_FREE_GB:
        problems.append(f"디스크 여유 {free:.0f}GB")
    return problems


def backup(state: dict, now: datetime) -> str | None:
    """오늘 백업이 없으면 만들고, 이 도구가 만든 오래된 백업만 지운다. 반환: 실패 문구."""
    today = now.date().isoformat()
    if now.hour < BACKUP_HOUR or state.get("backup_date") == today:
        return None
    done = run("bash", "infra/scripts/backup.sh", timeout=1800)
    name = next((line.removeprefix("backup written: backups/").strip() for line in done.stdout.splitlines()
                 if line.startswith("backup written: backups/")), None)
    if done.returncode or not name:
        return "DB 백업 실패"
    if run("bash", "infra/scripts/restore.sh", f"backups/{name}", "--verify-only", timeout=600).returncode:
        return "DB 백업 검증 실패"
    made = [*state.get("backups", []), name]
    for old in made[:-KEEP_BACKUPS]:
        folder = ROOT / "backups" / old
        if folder.parent == ROOT / "backups" and (folder / "manifest.json").is_file():
            shutil.rmtree(folder)
    state |= {"backup_date": today, "backups": made[-KEEP_BACKUPS:]}
    return None


def check(now: datetime | None = None) -> list[str]:
    """한 번 점검한다. 문제가 생기거나 풀렸을 때만 알린다."""
    state, now = load_state(), now or datetime.now()
    problems = find_problems() if docker_ready() else ["Docker가 켜지지 않음"]
    if not problems and (failed := backup(state, now)):
        problems = [failed]
    before = state.get("problems", [])
    if problems and problems != before:
        notify("문제: " + ", ".join(problems))
    elif before and not problems:
        notify("모든 서비스가 다시 정상입니다")
    save_state({**state, "checked_at": now.isoformat(timespec="seconds"), "problems": problems})
    return problems


def agents() -> dict[str, dict]:
    log = str(HOME / "watch.log")
    path = os.pathsep.join(dict.fromkeys(["/usr/local/bin", "/opt/homebrew/bin", *os.environ["PATH"].split(os.pathsep)]))
    return {
        # -s: 전원에 연결됐을 때만 잠자기를 막는다. 화면은 평소대로 꺼진다
        KEEP_AWAKE: {"ProgramArguments": ["/usr/bin/caffeinate", "-s"], "RunAtLoad": True, "KeepAlive": True},
        WATCH: {"ProgramArguments": [sys.executable, str(Path(__file__).resolve()), "check"], "RunAtLoad": True,
                "StartInterval": INTERVAL, "EnvironmentVariables": {"PATH": path, "PYTHONIOENCODING": "utf-8"},
                "StandardOutPath": log, "StandardErrorPath": log},
    }


def uninstall() -> None:
    for label in (KEEP_AWAKE, WATCH):
        run("launchctl", "bootout", f"gui/{os.getuid()}/{label}")
        (AGENTS / f"{label}.plist").unlink(missing_ok=True)


def install() -> int:
    HOME.mkdir(parents=True, exist_ok=True)
    AGENTS.mkdir(parents=True, exist_ok=True)
    uninstall()
    started = datetime.now().isoformat(timespec="seconds")
    for label, settings in agents().items():
        path = AGENTS / f"{label}.plist"
        path.write_bytes(plistlib.dumps({"Label": label, **settings}))
        # 방금 내린 같은 이름의 작업이 정리되는 동안은 등록이 거절될 수 있다
        for _ in range(5):
            done = run("launchctl", "bootstrap", f"gui/{os.getuid()}", str(path))
            if done.returncode == 0:
                break
            time.sleep(1)
        else:
            print(f"{label} 등록 실패: {done.stderr.strip()}", file=sys.stderr)
            return 1
    # 프로젝트가 데스크탑 폴더에 있으면 macOS가 백그라운드 접근을 막을 수 있어 첫 점검 결과까지 확인한다
    print("첫 점검을 기다립니다. '데스크탑 폴더 접근' 창이 뜨면 허용하세요.", flush=True)
    for _ in range(100):
        time.sleep(3)
        if load_state().get("checked_at", "") >= started:
            return status()
    print(f"첫 점검이 끝나지 않았습니다. {HOME / 'watch.log'} 를 확인하세요. 'Operation not permitted'이면 시스템 설정 > "
          f"개인정보 보호 및 보안에서 {sys.executable} 의 데스크탑 폴더 접근을 허용해야 합니다.", file=sys.stderr)
    return 1


def status() -> int:
    for label, name in ((KEEP_AWAKE, "잠자기 방지"), (WATCH, "자동 점검·백업")):
        on = run("launchctl", "print", f"gui/{os.getuid()}/{label}").returncode == 0
        print(f"{name}: {'켜짐' if on else '꺼짐'}")
    state = load_state()
    print(f"마지막 점검: {state.get('checked_at', '없음')}, 문제: {', '.join(state.get('problems', [])) or '없음'}")
    print(f"마지막 자동 백업: {state.get('backup_date', '없음')}")
    return 1 if state.get("problems") else 0


def main() -> int:
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if sys.platform != "darwin" or command not in ("install", "status", "uninstall", "check"):
        print("Mac에서 실행하세요: mac_service.py install | status | uninstall | check", file=sys.stderr)
        return 2
    if command == "uninstall":
        uninstall()
        return 0
    return {"install": install, "status": status, "check": lambda: int(bool(check()))}[command]()


if __name__ == "__main__":
    sys.exit(main())
