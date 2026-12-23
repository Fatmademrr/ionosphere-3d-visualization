# IONOLANDER web client: built with Node, served by an unprivileged nginx that forwards /api to the API.
# Build from the repository root:  docker build -f frontend/Dockerfile -t ionolander-web .

FROM node:22-slim AS build
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# The benchmark hook imports tools/bench/harness.js.
COPY tools/bench /src/tools/bench
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/frontend/dist /usr/share/nginx/html
EXPOSE 8080
