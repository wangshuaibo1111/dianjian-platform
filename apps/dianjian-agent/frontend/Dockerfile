# 构建参数：API 地址在 build 时注入（compose 里默认指向宿主机 8000 端口）。
FROM node:22-alpine AS build
WORKDIR /app
ARG VITE_API_URL=
ENV VITE_API_URL=$VITE_API_URL
ARG VITE_SHOP_URL=http://localhost:8082
ARG VITE_ALLOW_LOCAL_LOGIN=true
ENV VITE_SHOP_URL=$VITE_SHOP_URL
ENV VITE_ALLOW_LOCAL_LOGIN=$VITE_ALLOW_LOCAL_LOGIN
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
