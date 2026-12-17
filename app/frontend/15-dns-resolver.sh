#!/bin/sh
set -eu

mkdir -p /tmp/nginx/conf.d

resolvers=$(awk '/^nameserver[[:space:]]+/ {
    ip = $2
    if (index(ip, ":") > 0) {
        ip = "[" ip "]"
    }
    print ip
}' /etc/resolv.conf | tr '\n' ' ' | sed 's/[[:space:]]*$//')

if [ -n "$resolvers" ]; then
    printf 'resolver %s valid=10s;\n' "$resolvers" > /tmp/nginx/resolver.conf
else
    : > /tmp/nginx/resolver.conf
fi
