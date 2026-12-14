#!/bin/sh
# Build and syntax-check the installed artifact without running any host tasks.
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export ANSIBLE_COLLECTIONS_PATH="$work/collections"
mkdir -p "$work/dist" "$ANSIBLE_COLLECTIONS_PATH"
ansible-galaxy collection build --output-path "$work/dist"
set -- "$work"/dist/*.tar.gz
test "$#" -eq 1
python tests/metadata.py "$1"
ansible-galaxy collection install "$1" -p "$ANSIBLE_COLLECTIONS_PATH"
cd "$work"
ansible-playbook -i "localhost," --syntax-check tldrit.hardening.harden
