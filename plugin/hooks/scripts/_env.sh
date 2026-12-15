# Sourced by the Horus hook scripts and command launchers: finds the Python of the Horus backend.
# It calls no package manager, starts nothing and writes nothing.
horus_python() {
  if [ -z "$HORUS_BACKEND_DIR" ] && [ -f "$HOME/.horus/config" ]; then
    HORUS_BACKEND_DIR="$(sed -n 's/^HORUS_BACKEND_DIR="\(.*\)"$/\1/p' "$HOME/.horus/config" 2>/dev/null | head -n 1)"
  fi
  for candidate in "${HORUS_VENV:+$HORUS_VENV/bin/python}" "$HOME/Library/Caches/horus/backend-venv/bin/python" "${HORUS_BACKEND_DIR:+$HORUS_BACKEND_DIR/.venv/bin/python}"; do
    if [ -n "$candidate" ] && [ -x "$candidate" ]; then
      printf '%s' "$candidate"
      return 0
    fi
  done
  return 1
}
