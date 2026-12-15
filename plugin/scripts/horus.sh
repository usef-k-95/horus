#!/bin/sh
# Run the Supervisor console against the current engagement: scripts/horus.sh status
. "$(dirname "$0")/backend-env.sh"
HORUS_WORKSPACE="$WORKSPACE"  # exec takes a command, not an assignment: export it first
export HORUS_WORKSPACE
exec "$BACKEND/uvw" run --no-sync horus "$@"
