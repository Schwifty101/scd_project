#!/bin/sh
# Renders runtime config, then starts nginx. API_URL = gateway URL for the nginx proxy; API_URL_PUBLIC = base the browser calls (default /api).
set -eu
: "${API_URL:=http://gateway:8000}"
: "${API_URL_PUBLIC:=/api}"
export API_URL API_URL_PUBLIC
envsubst '${API_URL_PUBLIC}' < /etc/nginx/templates/config.js.template > /usr/share/nginx/html/config.js
envsubst '${API_URL}' < /etc/nginx/templates/nginx.conf.template > /etc/nginx/conf.d/default.conf
exec nginx -g 'daemon off;'
