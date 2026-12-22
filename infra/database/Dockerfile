# PostgreSQL·pgvector 이미지에 첫 기동용 DB 초기화 파일을 포함한다.
FROM pgvector/pgvector:pg17
COPY --chmod=0644 init/01-init.sh /docker-entrypoint-initdb.d/01-init.sh
