FROM node:22.23.4-alpine AS build

WORKDIR /repo

COPY package.json package-lock.json ./
COPY app/frontend/package.json ./app/frontend/package.json
COPY app/backend/package.json ./app/backend/package.json

RUN HUSKY=0 npm ci --workspace @guia/frontend --include-workspace-root

COPY app/frontend ./app/frontend
RUN npm run build --workspace @guia/frontend

FROM nginx:1.27.5-alpine

ENV PORT=8080 \
    NGINX_ENVSUBST_FILTER="^(PORT|API_URL)$" \
    NGINX_ENVSUBST_OUTPUT_DIR="/tmp/nginx/conf.d"

RUN rm -f /etc/nginx/conf.d/default.conf

COPY --from=build /repo/app/frontend/dist /usr/share/nginx/html
COPY app/frontend/nginx.conf /etc/nginx/nginx.conf
COPY --chmod=755 app/frontend/15-dns-resolver.sh /docker-entrypoint.d/15-dns-resolver.sh
COPY app/frontend/nginx.conf.template /etc/nginx/templates/default.conf.template

USER 101

EXPOSE 8080
