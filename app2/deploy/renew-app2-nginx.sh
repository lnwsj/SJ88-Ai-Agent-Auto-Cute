#!/bin/sh
set -eu
case " ${RENEWED_DOMAINS:-} " in
  *" app2.cutdee.com "*) nginx -t && systemctl reload nginx ;;
esac
