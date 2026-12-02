#!/usr/bin/env bash
# Installs WebKit and its system packages for scripts/webkit_check.mjs (ci.yml, pages.yml).
# The runner's apt mirror stalled here with no output for 15+ minutes (2026-12-02, twice), so stalled
# downloads now time out and the install is retried. The WebKit check itself is unchanged.
set -u
LIMIT=${WEBKIT_INSTALL_TIMEOUT:-300}  # seconds per attempt
SUDO=$(command -v sudo >/dev/null 2>&1 && [ "$(id -u)" != 0 ] && echo sudo || true)

if [ -d /etc/apt/apt.conf.d ]; then
  printf 'Acquire::Retries "5";\nAcquire::http::Timeout "30";\nAcquire::https::Timeout "30";\n' \
    | $SUDO tee /etc/apt/apt.conf.d/80-ci-net >/dev/null
fi

for i in 1 2 3; do
  if timeout -k 15 "$LIMIT" npx playwright install --with-deps webkit; then
    exit 0
  fi
  echo "::warning::WebKit install attempt $i failed or stalled after at most ${LIMIT}s; retrying"
  $SUDO pkill -x apt-get || true
  $SUDO pkill -x dpkg || true
  $SUDO dpkg --configure -a 2>/dev/null || true
  sleep 5
done
echo "::error::WebKit install failed 3 times"
exit 1
