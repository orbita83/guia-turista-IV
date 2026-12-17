#!/bin/sh
set -eu

resolvers=$(awk '/^nameserver[[:space:]]+/ {
    ip = $2
    if (index(ip, ":") > 0) {
        ip = "[" ip "]"
    }
    print ip
}' /etc/resolv.conf | tr '\n' ' ' | sed 's/[[:space:]]*$//')

if [ -n "$resolvers" ]; then
    printf 'resolver %s valid=10s;\n' "$resolvers" > /etc/nginx/resolver.conf
else
    : > /etc/nginx/resolver.conf
fi
