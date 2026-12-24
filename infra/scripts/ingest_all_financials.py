"""국내 상장 보통주 전체의 재무 주요계정을 200종목씩 나눠 받는다 (OpenDART, 주식 수 제외). 조건별 연구의 재무 조건에 쓴다.

analytics 작업 큐에 하나씩 넣고 끝나기를 기다린다. 중간에 멈추면 출력된 위치를 --start-offset에 넣어 이어서 받는다.
같은 날 같은 위치를 다시 실행해도 작업이 중복되지 않는다. OpenDART 하루 호출 한도를 넘지 않도록 --max-batches로 나눠 실행한다.

사용: python3 infra/scripts/ingest_all_financials.py [--years 3] [--start-offset 0] [--max-batches 5] [--port 8002]
"""

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
POLL_SECONDS = 5


def api_token(path):
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "ANALYTICS_API_TOKEN" and value.strip():
            return value.strip().strip("\"'")
    raise ValueError("환경 파일의 ANALYTICS_API_TOKEN을 확인하세요.")


def request(base, token, path, body=None, key=None):
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    if key:
        headers["Idempotency-Key"] = key
    req = Request(f"{base}/api/v1/{path}", data=None if body is None else json.dumps(body).encode(), headers=headers)
    try:
        with urlopen(req, timeout=60) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"{path}: HTTP {exc.code} {exc.read().decode(errors='replace')[:300]}") from None
    except URLError:
        raise RuntimeError(f"{path}: analytics 연결 실패") from None


def wait(base, token, job_id, timeout):
    """작업이 끝날 때까지 기다려 결과를 돌려준다."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = request(base, token, f"jobs/{job_id}")
        if job["status"] == "succeeded":
            return job["result"] or {}
        if job["status"] in ("failed", "cancelled"):
            raise RuntimeError(f"작업 {job_id} {job['status']}: {job.get('error')}")
        time.sleep(POLL_SECONDS)
    raise RuntimeError(f"작업 {job_id}가 {timeout}초 안에 끝나지 않았습니다 (analytics-worker가 켜져 있는지 확인).")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--years", type=int, default=3)
    parser.add_argument("--start-offset", type=int, default=0)
    parser.add_argument("--max-batches", type=int, default=5, help="한 번 실행에 받을 묶음 수 (묶음 하나가 200종목)")
    parser.add_argument("--provider", default="opendart")
    parser.add_argument("--port", type=int, default=8002, help="analytics 포트 (개발 스택은 18002)")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--timeout", type=int, default=3600, help="묶음 하나를 기다리는 최대 초")
    args = parser.parse_args(argv)
    offset = args.start_offset
    try:
        token, base = api_token(args.env_file), f"http://127.0.0.1:{args.port}"
        for _ in range(args.max_batches):
            params = {"provider": args.provider, "years": args.years, "listed_offset": offset}
            if args.provider == "opendart":
                params["include_share_counts"] = False
            job = request(base, token, "jobs", {"kind": "ingest_financials", "params": params},
                          key=f"financials-all:{date.today()}:{args.provider}:{args.years}:{offset}")
            result = wait(base, token, job["id"], args.timeout)
            print(f"위치 {offset}: {result.get('instruments', 0)}종목, 수집 상태 {result.get('status')}", flush=True)
            offset = result.get("next_offset")
            if offset is None:
                print("전 종목을 모두 받았습니다.")
                return 0
        print(f"여기까지 받았습니다. 이어서 받으려면 --start-offset {offset}")
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"실패: {exc} (이어서 받으려면 --start-offset {offset})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
