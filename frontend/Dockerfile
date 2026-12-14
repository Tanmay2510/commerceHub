# The React app. Node builds it into plain files, and Nginx serves them. Node itself is not in the final image.

FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build


# The official Nginx image, changed to run as a normal user instead of root (D32).
FROM nginxinc/nginx-unprivileged:1.30-alpine
ENV PORT=8080
# At startup, the image fills in ${PORT} and puts the result in /etc/nginx/conf.d/.
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
