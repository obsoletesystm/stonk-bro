FROM node:20-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
# The image tag, shown in the sidebar. Pass --build-arg APP_VERSION=<tag>
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
RUN npm run build  # tsc, then vite build: a type error fails the image build

FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
