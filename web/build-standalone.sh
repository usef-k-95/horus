#!/bin/sh
# Builds web/dist with web/build.py. Kept because tools/deploy-site.sh calls it before deploying.
cd "$(dirname "$0")" && exec python3 build.py "$@"
