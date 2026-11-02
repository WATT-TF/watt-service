# syntax=docker/dockerfile:1
# 화면 이미지: 빌드 → nginx 정적 서빙, /api 는 api 서비스로 넘긴다. 빌드 컨텍스트: fe/
FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# 이미지는 api 와 함께 뜨므로 실제 API 로 빌드한다(코드 기본값은 목업). 목업 화면이 필요하면 --build-arg VITE_USE_MOCK=true
ARG VITE_USE_MOCK=false
ENV VITE_USE_MOCK=$VITE_USE_MOCK
RUN npm run build

FROM nginx:1.27-alpine AS web
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
