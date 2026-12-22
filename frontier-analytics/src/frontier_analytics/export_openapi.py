"""현재 FastAPI 앱의 OpenAPI 문서를 contracts/openapi-v1.json으로 내보내는 스크립트 (`python -m frontier_analytics.export_openapi`)."""

import json
import pathlib

from frontier_analytics.main import app

CONTRACT = pathlib.Path(__file__).resolve().parents[2] / "contracts" / "openapi-v1.json"

if __name__ == "__main__":
    CONTRACT.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {CONTRACT}")
