# CEO 화면 이미지: Node로 정적 파일을 빌드하고 Caddy가 제공한다. /api 요청은 core로 넘긴다(내부 포트 8080).
FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM caddy:2.11.9-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
EXPOSE 8080
