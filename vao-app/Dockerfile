FROM node:22-alpine AS deps
WORKDIR /srv
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22-alpine AS build
WORKDIR /srv
# The browser calls the API at this address, so it is baked into the build. A different
# address needs a rebuild.
ARG NEXT_PUBLIC_API_URL
# Optional per-client name shown on the login page (see lib/client.ts).
ARG NEXT_PUBLIC_CLIENT_NAME_EN=""
ARG NEXT_PUBLIC_CLIENT_NAME_AR=""
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL \
    NEXT_PUBLIC_CLIENT_NAME_EN=$NEXT_PUBLIC_CLIENT_NAME_EN \
    NEXT_PUBLIC_CLIENT_NAME_AR=$NEXT_PUBLIC_CLIENT_NAME_AR \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /srv/node_modules ./node_modules
COPY . .
RUN test -n "$NEXT_PUBLIC_API_URL" && npm run build

FROM node:22-alpine AS run
WORKDIR /srv
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
RUN adduser -S -u 10001 vao
COPY --from=build --chown=vao /srv/.next/standalone ./
COPY --from=build --chown=vao /srv/.next/static ./.next/static
USER vao
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
  CMD wget -qO- http://127.0.0.1:3000/login >/dev/null || exit 1
CMD ["node", "server.js"]
