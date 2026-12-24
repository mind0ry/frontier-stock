"""전 종목 규칙 계좌(market_pick)를 과거 기간으로 돌려 본다.

피할 조건을 쓴 계좌, 쓰지 않은 계좌, 하락장에 쉬는 계좌를 같은 자본으로 만들어 수익률을 비교한다.

과거 재생 전용 계좌만 만들며 일반 모의 계좌와 섞이지 않는다. 같은 이름으로 다시 실행하면 이어서 진행한다. 실제 주문은 없다.
피할 조건은 2024-02-29 이후 자료까지 보고 정했으므로 결과는 동작 확인과 참고용이며 성과의 증거가 아니다.

사용: python3 infra/scripts/replay_market_pick.py --start 2021-06-01 --end 2026-12-01 [--port 8002] [--cash 100000000] [--size 20]
"""

import argparse
import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
KST = ZoneInfo("Asia/Seoul")
# analytics가 한 번에 옮겨 주는 최대 기간(400일)보다 짧게 끊는다
STEP = timedelta(days=90)


def api_token(path):
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "ANALYTICS_API_TOKEN" and value.strip():
            return value.strip().strip("\"'")
    raise ValueError("환경 파일의 ANALYTICS_API_TOKEN을 확인하세요.")


def request(base, token, path, *, params=None, body=None):
    url = f"{base}/api/v1/{path}" + (f"?{urlencode(params, doseq=True)}" if params else "")
    req = Request(url, data=None if body is None else json.dumps(body).encode(),
                  headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=600) as response:
            return json.load(response)
    except HTTPError as exc:
        # 응답 본문에는 비밀값이 없다(analytics의 오류 설명)
        raise RuntimeError(f"{path}: HTTP {exc.code} {exc.read().decode(errors='replace')[:300]}") from None
    except URLError:
        raise RuntimeError(f"{path}: analytics 연결 실패") from None


def evening(day):
    """그날 한국 시각 20시 (재생 계좌가 하루를 처리하는 시각)."""
    return datetime.combine(day, time(20), KST)


def steps(clock, end):
    """clock 다음부터 end까지 STEP 간격의 시각."""
    result = []
    while clock < end:
        clock = min(clock + STEP, end)
        result.append(clock)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--port", type=int, default=8002, help="analytics 포트 (개발 스택은 18002)")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--cash", default="100000000")
    parser.add_argument("--size", type=int, default=20)
    parser.add_argument("--data-source", default="data_go_kr")
    parser.add_argument("--allow-synthetic", action="store_true", help="가짜 시세로 동작만 확인할 때")
    args = parser.parse_args(argv)
    if args.start >= args.end:
        parser.error("--start는 --end보다 앞이어야 합니다")
    try:
        token, base = api_token(args.env_file), f"http://127.0.0.1:{args.port}"
        label = f"{args.start:%y%m%d}-{args.cash}-{args.size}"
        cases = {f"재생 전 종목 규칙 {label}": {"size": args.size}, f"재생 전 종목 기준 {label}": {"size": args.size, "avoid": []},
                 f"재생 전 종목 하락장 쉬기 {label}": {"size": args.size, "cash_in_downtrend": True}}
        existing = {a["name"]: a for a in request(base, token, "paper/accounts", params={"replay": "true"})}
        accounts = []
        for name, params in cases.items():
            accounts.append(existing.get(name) or request(base, token, "paper/accounts", body={
                "name": name, "currency": "KRW", "initial_cash": args.cash, "strategy": "market_pick", "strategy_params": params,
                "data_source": args.data_source, "allow_synthetic": args.allow_synthetic, "comparison_group": "quant",
                "replay_start": evening(args.start).isoformat()}))
        for account in accounts:
            clock = datetime.fromisoformat(account["replay_clock"])
            for to in steps(clock, evening(args.end)):
                account = request(base, token, f"paper/accounts/{account['id']}/advance", body={"to": to.isoformat()})
                print(f"{account['name']}: {to:%Y-%m-%d}까지, 수익률 {float(account['return']) * 100:+.2f}%", flush=True)
        result = request(base, token, "paper/comparison", params={
            "currency": "KRW", "account_id": [a["id"] for a in accounts], "replay": "true",
            "include_synthetic": str(args.allow_synthetic).lower()})
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"실패: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
