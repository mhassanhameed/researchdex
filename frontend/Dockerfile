# syntax=docker/dockerfile:1.7
# ResearchDex web image (Stage 7): the built SPA served by Caddy, which also proxies /api to the
# API container on the same origin and terminates TLS (infra/caddy/Caddyfile, ADR 0015).

# ---------------------------------------------------------------- build
FROM node:22-alpine AS build
WORKDIR /web
RUN corepack enable
COPY package.json pnpm-lock.yaml ./
RUN --mount=type=cache,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile
COPY . .
# VITE_DEMO=1 builds the offline demo (Slice 4); the default is the live app.
ARG VITE_DEMO=""
ENV VITE_DEMO=${VITE_DEMO}
RUN pnpm build

# ---------------------------------------------------------------- serve
FROM caddy:2.10.2-alpine AS web
COPY --from=build /web/dist /srv
# Named build context `caddy` = infra/caddy (compose and CI provide it).
COPY --from=caddy Caddyfile /etc/caddy/Caddyfile
