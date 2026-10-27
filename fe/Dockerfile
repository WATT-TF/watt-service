# syntax=docker/dockerfile:1
# 화면 이미지: 빌드 → nginx 정적 서빙, /api 는 api 서비스로 넘긴다. 빌드 컨텍스트: fe/
FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine AS web
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
