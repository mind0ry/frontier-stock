"""통합 Compose 내부 서비스 토큰을 교체하고 인증 확인 실패 시 기존 상태로 되돌린다."""

import argparse
import json
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGETS = {"core": "CORE_API_TOKEN", "analytics": "ANALYTICS_API_TOKEN", "memory": "MEMORY_API_TOKEN",
           "execution": "EXECUTION_API_TOKEN"}

# 토큰은 컨테이너 환경 또는 표준 입력으로만 넘긴다. 검증 결과는 프로세스 종료 코드로 돌려준다.
PROBE = """
from http.client import HTTPConnection
import os
import sys


def status(path, token=None):
    connection = HTTPConnection(host, 8000, timeout=5)
    headers = {"Authorization": "Bearer " + token} if token else {}
    try:
        connection.request("GET", path, headers=headers)
        return connection.getresponse().status
    finally:
        connection.close()


host, variable = sys.argv[1:]
token = os.environ[variable]
rejected = sys.stdin.read()
if status("/ready") != 200 or status("/api/v1/status", token) != 200 or status("/api/v1/status") != 401:
    raise SystemExit(1)
if rejected and status("/api/v1/status", rejected) != 401:
    raise SystemExit(1)
"""
READ_TOKEN = "import os, sys; sys.stdout.write(os.environ.get(sys.argv[1], ''))"


class RotationError(Exception):
    pass


class Compose:
    def __init__(self, env_file, mode, project):
        self.command = ["docker", "compose", "--env-file", str(env_file), "-f", "compose.yaml", "-f", f"compose.{mode}.yaml"]
        # 선택 프로필의 서비스도 설정 조회에 포함해야 켜져 있을 때 함께 갱신된다
        self.command += ["--profile", "execution", "--profile", "telegram"]
        if project:
            self.command += ["--project-name", project]
        self.env = os.environ.copy()

    def use_file_token(self, key):
        self.env.pop(key, None)

    def run(self, args, *, stdin=""):
        result = subprocess.run(self.command + args, cwd=ROOT, env=self.env, input=stdin, capture_output=True, text=True)
        if result.returncode:
            # Compose 오류나 컨테이너 출력에 설정값이 포함될 수 있으므로 명령 종류만 보고한다.
            raise RotationError(f"Docker Compose {args[0]} 실행 실패")
        return result.stdout

    def configuration(self, *, interpolate):
        options = [] if interpolate else ["--no-interpolate"]
        return json.loads(self.run(["config", "--format", "json", *options]))["services"]

    def verify(self, receiver, bindings, expected, rejected=""):
        for service, variable in bindings.items():
            token = self.run(["exec", "-T", service, "python", "-c", READ_TOKEN, variable])
            if token != expected:
                raise RotationError(f"{service}의 실행 중인 토큰이 적용할 설정과 다릅니다")
            self.run(["exec", "-T", service, "python", "-c", PROBE, receiver, variable], stdin=rejected)


def environment(config):
    values = config.get("environment") or {}
    if isinstance(values, list):
        return dict(value.split("=", 1) for value in values if "=" in value)
    return values


def affected_services(services, receiver, key):
    reference = re.compile(r"\$\{" + key + r"(?:[}:?+\-])")
    bindings = {}
    for name, config in services.items():
        variables = [var for var, value in environment(config).items() if reference.search(str(value))]
        if len(variables) > 1:
            raise RotationError(f"{name}의 서비스 토큰 환경변수를 하나로 결정할 수 없습니다")
        if variables:
            bindings[name] = variables[0]
    if bindings.get(receiver) != "API_TOKEN":
        raise RotationError("대상 서비스의 토큰 연결을 Compose에서 확인하지 못했습니다")
    return bindings


def replace_token(contents, key, value):
    prefix = rb"^([ \t]*(?:export[ \t]+)?" + key.encode("ascii") + rb"[ \t]*=[ \t]*)[^\r\n]*"
    updated, count = re.subn(prefix, lambda match: match[1] + value.encode("ascii"), contents, flags=re.MULTILINE)
    if count != 1:
        raise RotationError(f"환경 파일에서 {key}를 정확히 한 번 정의해야 합니다")
    return updated


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=".env.token-rotation-", delete=False) as temp:
        staged = Path(temp.name)
        try:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            temp.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def apply_rotation(compose, env_file, receiver, active, stopped, contents, expected, rejected):
    compose.run(["stop", *active])
    atomic_write(env_file, contents)
    # 사용 중인 서비스만 기동하고, 중지 상태인 컨테이너는 나중에 start로 켜도 새 설정을 쓰게 한다.
    options = ["--no-deps", "--no-build", "--pull", "never", "--force-recreate"]
    if stopped:
        compose.run(["up", "--no-start", *options, *stopped])
    compose.run(["up", "-d", *options, "--wait", "--wait-timeout", "90", *active])
    compose.verify(receiver, active, expected, rejected)


def rotate(compose, env_file, receiver):
    key = TARGETS[receiver]
    compose.use_file_token(key)
    backup = env_file.with_name(env_file.name + ".token-rotation.bak")
    descriptor = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    keep_backup = False
    try:
        with os.fdopen(descriptor, "wb") as saved:
            original = env_file.read_bytes()
            saved.write(original)
            saved.flush()
            os.fsync(saved.fileno())
        new = secrets.token_hex(24)
        updated = replace_token(original, key, new)
        all_bindings = affected_services(compose.configuration(interpolate=False), receiver, key)
        running = set(compose.run(["ps", "--status", "running", "--services"]).splitlines())
        current = set(compose.run(["ps", "--all", "--services"]).splitlines())
        active = {name: var for name, var in all_bindings.items() if name in running}
        stopped = [name for name in all_bindings if name in current and name not in running]
        if receiver not in active:
            raise RotationError("교체 대상 API가 실행 중이어야 합니다")

        configured = compose.configuration(interpolate=True)
        old = environment(configured[receiver])["API_TOKEN"]
        if not old:
            raise RotationError("기존 서비스 토큰이 비어 있습니다")
        compose.verify(receiver, active, old)
        print(f"교체 서비스 {' '.join(active)}", flush=True)
        if stopped:
            print(f"중지 상태로 갱신 {' '.join(stopped)}", flush=True)
        try:
            apply_rotation(compose, env_file, receiver, active, stopped, updated, new, old)
        except (OSError, RotationError, KeyboardInterrupt):
            try:
                apply_rotation(compose, env_file, receiver, active, stopped, original, old, new)
            except (OSError, RotationError, KeyboardInterrupt):
                keep_backup = True
                raise RotationError(f"자동 복구 실패. 기존 환경 파일 {backup}") from None
            raise RotationError("교체 실패로 기존 토큰과 서비스를 복구했습니다") from None
    finally:
        if not keep_backup:
            backup.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="내부 서비스 API 토큰 교체 및 복구")
    parser.add_argument("service", choices=TARGETS)
    parser.add_argument("--mode", choices=("local", "prod"), default="prod", help="prod=운영, local=개발")
    parser.add_argument("--env-file", type=Path, help="기본값: 운영 .env, 개발 .env.dev")
    parser.add_argument("--project-name")
    args = parser.parse_args()
    env_file = (args.env_file or ROOT / (".env" if args.mode == "prod" else ".env.dev")).absolute()
    if not env_file.is_file() or env_file.is_symlink():
        parser.exit(1, "교체할 환경 파일을 일반 파일로 지정하세요.\n")
    try:
        rotate(Compose(env_file, args.mode, args.project_name), env_file, args.service)
    except FileExistsError:
        parser.exit(1, "이미 교체가 진행 중이거나 복구용 환경 파일이 남아 있습니다.\n")
    except (OSError, RotationError, ValueError, KeyError) as exc:
        reason = str(exc) if isinstance(exc, RotationError) else type(exc).__name__
        parser.exit(1, f"토큰 교체 실패. {reason}\n")
    print("새 토큰 허용, 이전 토큰 거부 및 서비스 간 인증을 확인했습니다.")


if __name__ == "__main__":
    main()
