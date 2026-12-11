#!/bin/sh
# Runs the service as the unprivileged user "scan" (uid 10001). Started as root, the default, it
# first hands the data folder to that user and then drops root for good. Started as any other user
# (docker run --user), it runs as that user and the data folder must already be writable.
set -e
umask 077  # new files and folders: nobody but the service can read them
if [ "$(id -u)" = "0" ]; then
  d="${DATA_DIR:-/data}"
  mkdir -p "$d"
  # Deepest first: a folder handed over before its files could no longer be entered by a root
  # that keeps only CHOWN (no DAC_OVERRIDE), as under cap_drop: ALL.
  find "$d" -depth ! -user scan -exec chown -h scan:scan {} +
  exec setpriv --reuid=10001 --regid=10001 --clear-groups "$@"
fi
exec "$@"
