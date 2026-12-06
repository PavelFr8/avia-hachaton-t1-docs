# Сборка из корня репозитория: docker compose build
FROM node:22-alpine AS build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
COPY contracts/ /app/contracts/
COPY eval/checkpoint/txt-timings.json /app/eval/checkpoint/txt-timings.json
COPY corpus/synthetic/set_A/ /app/corpus/synthetic/set_A/
COPY corpus/synthetic/demo/ /app/corpus/synthetic/demo/
COPY corpus/synthetic/set_B/ /app/corpus/synthetic/set_B/
COPY corpus/real/transcripts/ /app/corpus/real/transcripts/
RUN npm run build

FROM nginx:1.27-alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/frontend/dist /usr/share/nginx/html
