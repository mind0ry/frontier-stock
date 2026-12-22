# memory 서비스 컨테이너 이미지. uv.lock 기준으로 의존성을 설치하고 비root 사용자로 uvicorn 실행(내부 포트 8000). 같은 이미지로 alembic 마이그레이션·모델 다운로드·재임베딩도 실행한다. 모델은 /data/models 볼륨에 둔다.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.7.8 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
ENV PATH=/opt/venv/bin:$PATH PYTHONPATH=/app/src PYTHONUNBUFFERED=1
RUN useradd --create-home app && mkdir -p /data/models && chown app /data/models
COPY migrations ./migrations
COPY src ./src
USER app
EXPOSE 8000
CMD ["uvicorn", "frontier_memory.main:app", "--host", "0.0.0.0", "--port", "8000"]
