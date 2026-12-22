# Doxa frontend: Vite build served by nginx, which also proxies /api to the backend.
# Build from front/:   docker build -t doxa-front .
FROM docker.io/library/node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Vite bakes these into the bundle at build time (public values, never secrets).
ARG VITE_API_BASE_URL=/api/v1
ARG VITE_GOOGLE_CALENDAR_ID=
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL} \
    VITE_GOOGLE_CALENDAR_ID=${VITE_GOOGLE_CALENDAR_ID}
RUN npm run build

FROM docker.io/nginxinc/nginx-unprivileged:1.28-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
