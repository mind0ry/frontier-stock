"""임베딩 모델 내려받기 스크립트 (`python -m frontier_memory.embeddings.download [--dest DIR]`).

기본 출처: Hugging Face의 multilingual-e5-small ONNX 변환본(EMBEDDING_MODEL_BASE_URL로 변경 가능, 원 모델 라이선스 MIT).
받은 파일의 sha256과 출처를 manifest.json에 기록한다. 이미 있으면 다시 받지 않는다(--force로 강제).
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

from frontier_memory.config import get_settings
from frontier_memory.embeddings.onnx import file_digest

# (원격 경로, 저장 이름)
FILES = (("onnx/model.onnx", "model.onnx"), ("tokenizer.json", "tokenizer.json"))


def download(dest: Path, base_url: str, force: bool = False) -> dict:
    dest.mkdir(parents=True, exist_ok=True)
    manifest = {"source": base_url, "downloaded_at": datetime.now(timezone.utc).isoformat(), "files": {}}
    with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30, read=600)) as client:
        for remote, local in FILES:
            target = dest / local
            if force or not target.exists():
                tmp = target.with_suffix(target.suffix + ".part")
                with client.stream("GET", f"{base_url.rstrip('/')}/{remote}") as response:
                    response.raise_for_status()
                    with tmp.open("wb") as f:
                        for chunk in response.iter_bytes(1 << 20):
                            f.write(chunk)
                tmp.replace(target)
            manifest["files"][local] = {"remote": remote, "sha256": file_digest(target), "bytes": target.stat().st_size}
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="multilingual-e5-small ONNX 모델 내려받기")
    parser.add_argument("--dest", default=settings.embedding_model_dir)
    parser.add_argument("--base-url", default=settings.embedding_model_base_url)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    manifest = download(Path(args.dest), args.base_url, args.force)
    json.dump(manifest, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
