#!/bin/sh
set -eu

RESOLV_CONF="${RESOLV_CONF:-/etc/resolv.conf}"
NGINX_TMP_DIR="${NGINX_TMP_DIR:-/tmp/nginx}"

mkdir -p "$NGINX_TMP_DIR/conf.d"

resolvers=""
if [ -r "$RESOLV_CONF" ]; then
    resolvers=$(awk '/^nameserver[[:space:]]+/ {
        ip = $2
        if (index(ip, ":") > 0) {
            ip = "[" ip "]"
        }
        print ip
    }' "$RESOLV_CONF" | tr '\n' ' ' | sed 's/[[:space:]]*$//')
fi

if [ -n "$resolvers" ]; then
    printf 'resolver %s valid=10s;\n' "$resolvers" > "$NGINX_TMP_DIR/resolver.conf"
else
    : > "$NGINX_TMP_DIR/resolver.conf"
fi

raw_api_url="${API_URL:-}"
while [ "${raw_api_url%/}" != "$raw_api_url" ]; do
    raw_api_url=${raw_api_url%/}
done

if [ -z "$raw_api_url" ]; then
    echo "15-dns-resolver.sh: erro: API_URL vazia ou ausente." >&2
    exit 1
fi

case "$raw_api_url" in
    *\"*|*\;*|*[[:space:]]*)
        echo "15-dns-resolver.sh: erro: API_URL contem caracteres invalidos." >&2
        exit 1
        ;;
esac

case "$raw_api_url" in
    http://*|https://*)
        normalized_url="$raw_api_url"
        ;;
    *)
        normalized_url="http://$raw_api_url"
        ;;
esac

scheme=${normalized_url%%://*}
rest=${normalized_url#*://}
case "$rest" in
    */*)
        authority=${rest%%/*}
        path_part="/${rest#*/}"
        ;;
    *)
        authority="$rest"
        path_part=""
        ;;
esac

case "$authority" in
    \[*\]:*)
        host=${authority%]:*}]
        port_part=":${authority##*]:}"
        ;;
    \[*\])
        host="$authority"
        port_part=""
        ;;
    *:*)
        host=${authority%%:*}
        port_part=":${authority#*:}"
        ;;
    *)
        host="$authority"
        port_part=""
        ;;
esac

if [ -z "$host" ]; then
    echo "15-dns-resolver.sh: erro: host ausente em API_URL." >&2
    exit 1
fi

resolved_host="$host"
case "$host" in
    *.*|*:*)
        ;;
    *)
        k8s_fallback=""
        search_domains=""
        if [ -r "$RESOLV_CONF" ]; then
            search_domains=$(awk '/^(search|domain)[[:space:]]+/ {
                for (i = 2; i <= NF; i++) {
                    print $i
                }
            }' "$RESOLV_CONF")
        fi
        for domain in $search_domains; do
            clean_domain=${domain%.}
            [ -n "$clean_domain" ] || continue
            candidate="${host}.${clean_domain}"
            if [ -z "$k8s_fallback" ]; then
                case "$clean_domain" in
                    *.svc.cluster.local)
                        k8s_fallback="$candidate"
                        ;;
                esac
            fi
            if getent ahosts "$candidate" >/dev/null 2>&1; then
                resolved_host="$candidate"
                break
            fi
        done
        if [ "$resolved_host" = "$host" ] && [ -n "$k8s_fallback" ]; then
            resolved_host="$k8s_fallback"
        fi
        ;;
esac

resolved_api_url="${scheme}://${resolved_host}${port_part}${path_part}"
printf 'set $api_upstream "%s";\n' "$resolved_api_url" > "$NGINX_TMP_DIR/api_upstream.conf"
echo "15-dns-resolver.sh: upstream configurado para ${resolved_api_url}"
