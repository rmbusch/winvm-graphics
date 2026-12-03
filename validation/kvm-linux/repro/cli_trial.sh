#!/bin/sh
# Packaged CLI trial inside the dedicated container, invoked by trial_host.sh.
# Usage: cli_trial.sh NAME MAX_SECONDS [HOSTMEM_GIB [RENDER_NODE]]
set -eu
exec python3 /lab/src/lab.py cli "$@"
