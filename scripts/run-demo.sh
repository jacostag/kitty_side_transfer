#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)"
TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/kitty-side-transfer-demo.XXXXXX")"
trap 'rm -rf "${TMP_ROOT}"' EXIT

REMOTE_DIR="${TMP_ROOT}/remote"
LOCAL_DIR="${TMP_ROOT}/local"
BIN_DIR="${TMP_ROOT}/bin"
mkdir -p "${REMOTE_DIR}/lorem_docs" "${REMOTE_DIR}/ipsum_assets" "${REMOTE_DIR}/dolor_archive" \
  "${LOCAL_DIR}/sit_project" "${LOCAL_DIR}/amet_notes" "${BIN_DIR}"

# Populate remote side with lorem ipsum sample files
printf 'Lorem ipsum dolor sit amet, consectetur adipiscing elit.\n%.0s' {1..40} > "${REMOTE_DIR}/lorem_ipsum.md"
printf 'Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua.\n%.0s' {1..120} > "${REMOTE_DIR}/consectetur.log"
printf 'Ut enim ad minim veniam, quis nostrud exercitation ullamco.\n%.0s' {1..20} > "${REMOTE_DIR}/adipiscing.toml"
printf 'Duis aute irure dolor in reprehenderit in voluptate velit.\n%.0s' {1..15} > "${REMOTE_DIR}/lorem_docs/chapter_one.txt"
printf 'Excepteur sint occaecat cupidatat non proident.\n%.0s' {1..10} > "${REMOTE_DIR}/.env.example"

# Populate local side with lorem ipsum sample files
printf 'Local lorem ipsum draft content.\n%.0s' {1..30} > "${LOCAL_DIR}/draft_lorem.md"
printf 'Local ipsum notes content.\n%.0s' {1..15} > "${LOCAL_DIR}/amet_notes/summary.txt"
printf 'Local config sample.\n%.0s' {1..8} > "${LOCAL_DIR}/sit_project/config.yaml"
printf 'Hidden local dotfile.\n' > "${LOCAL_DIR}/.gitignore"

# Fake ssh shim: executes the remote command locally against REMOTE_DIR
cat > "${BIN_DIR}/ssh" <<'EOF'
#!/usr/bin/env bash
exec sh -c "${@: -1}"
EOF
chmod 0755 "${BIN_DIR}/ssh"

# Fake kitten shim: simulates transfer output cleanly without touching real hosts
cat > "${BIN_DIR}/kitten" <<'EOF'
#!/usr/bin/env bash
echo "Simulated transfer complete: lorem_ipsum.md -> local"
exit 0
EOF
chmod 0755 "${BIN_DIR}/kitten"

PAYLOAD="$(python3 - "${REMOTE_DIR}" "${LOCAL_DIR}" <<'PY'
import json, sys
print(json.dumps({
    "kssh_argv": ["kitten", "ssh", "demo@lorem.example"],
    "remote_cwd": sys.argv[1],
    "local_cwd": sys.argv[2],
}))
PY
)"

export PATH="${BIN_DIR}:${PATH}"
exec python3 "${REPO_DIR}/side_transfer_ui.py" "${PAYLOAD}"
