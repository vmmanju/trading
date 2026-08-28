#!/bin/bash
apt-get update && apt-get install -y nginx
cat << "EOF" > /etc/nginx/sites-available/hdfc-proxy
server {
    listen 8080;
    server_name _;

    location /oapi/ {
        proxy_pass https://developer.hdfcsec.com/oapi/;
        proxy_set_header Host developer.hdfcsec.com;
        proxy_ssl_name developer.hdfcsec.com;
        proxy_ssl_server_name on;
        proxy_ssl_protocols TLSv1.2 TLSv1.3;

        proxy_set_header Authorization $http_authorization;
        proxy_set_header Content-Type $http_content_type;
        proxy_set_header User-Agent $http_user_agent;

        proxy_buffering off;
        proxy_read_timeout 30s;
        proxy_connect_timeout 10s;
    }

    location /health {
        return 200 "OK";
        add_header Content-Type text/plain;
    }
}
EOF
ln -sf /etc/nginx/sites-available/hdfc-proxy /etc/nginx/sites-enabled/default
systemctl restart nginx
