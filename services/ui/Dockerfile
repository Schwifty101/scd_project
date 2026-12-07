# build: docker build -f services/ui/Dockerfile -t idea/ui:dev .   (context = repo root)
FROM nginxinc/nginx-unprivileged:1.27.3-alpine
USER root
RUN apk upgrade --no-cache
COPY services/ui/static /usr/share/nginx/html
COPY services/ui/nginx.conf.template /etc/nginx/templates/nginx.conf.template
COPY services/ui/config.js.template /etc/nginx/templates/config.js.template
COPY services/ui/docker-entrypoint.sh /idea-entrypoint.sh
RUN chmod +x /idea-entrypoint.sh && chown nginx /usr/share/nginx/html
USER 101
ENV API_URL=http://gateway:8000 API_URL_PUBLIC=/api
EXPOSE 8080
# idea-entrypoint.sh: envsubst config.js.template -> html/config.js, then exec /docker-entrypoint.sh nginx -g 'daemon off;'
ENTRYPOINT ["/idea-entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]
