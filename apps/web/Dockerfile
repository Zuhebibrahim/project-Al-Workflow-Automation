# syntax=docker/dockerfile:1.7
FROM node:26-alpine AS builder

# VITE_* args are baked into the production bundle so the frontend knows
# its API base and current environment (drives the DevTokenWarning banner).
ARG VITE_API_BASE_URL=http://localhost:8000
ARG VITE_APP_ENV=local
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL} \
    VITE_APP_ENV=${VITE_APP_ENV}

WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.29-alpine AS runtime

# Refresh the index and apply any outstanding security upgrades so the
# Trivy image scan does not flag fixed-but-not-yet-rebuilt CVEs in the
# nginx:*-alpine base layer (openssl, libxml2, libpng, musl, etc.).
RUN apk -U upgrade --no-cache \
    && apk add --no-cache curl \
    && addgroup -g 1000 web \
    && adduser -G web -u 1000 -D -s /sbin/nologin web

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html
RUN chown -R web:web /usr/share/nginx/html /var/cache/nginx /var/log/nginx /etc/nginx/conf.d \
 && touch /var/run/nginx.pid && chown web:web /var/run/nginx.pid

USER web

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD curl -fsS http://localhost:8080/healthz || exit 1

CMD ["nginx", "-g", "daemon off;"]
