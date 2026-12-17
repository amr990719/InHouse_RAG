# Build from the frontend/ directory: docker build -f apps/web/Dockerfile frontend
FROM node:22-slim AS build
RUN corepack enable
WORKDIR /repo
COPY . .
RUN pnpm install --frozen-lockfile --filter @inhouse/web...
RUN pnpm --filter @inhouse/web build

FROM node:22-slim
ENV NODE_ENV=production PORT=3000 HOSTNAME=0.0.0.0
WORKDIR /srv
COPY --from=build /repo/apps/web/.next/standalone ./
COPY --from=build /repo/apps/web/.next/static ./apps/web/.next/static
USER node
# BACKEND_URL is read at runtime (server side only).
CMD ["node", "apps/web/server.js"]
