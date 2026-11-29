#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
prefix="$HOME/.local"
skills_dir=
usage() {
    printf 'Usage: %s [--prefix PATH] [--skills-dir PATH]\n' "$0"
}
while (( $# )); do
    case "$1" in
        --prefix|--skills-dir)
            if [[ ! ${2:-} ]]; then usage >&2; exit 2; fi
            if [[ $1 == --prefix ]]; then prefix=$2; else skills_dir=$2; fi
            shift 2
            ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "otb-ops requires Python 3.10+")'
install -d -- "$prefix/bin" "$prefix/lib/otb-ops/otb_ops"
install -m 0644 -- "$root"/src/otb_ops/*.py "$prefix/lib/otb-ops/otb_ops/"
install -m 0755 -- "$root/bin/otb-ops" "$prefix/bin/otb-ops"
printf 'CLI: %s\n' "$prefix/bin/otb-ops"
if [[ $skills_dir ]]; then
    install -d -- "$skills_dir/otb-ops"
    cp -R -- "$root/skills/otb-ops/." "$skills_dir/otb-ops/"
    printf 'Skill: %s\n' "$skills_dir/otb-ops/SKILL.md"
fi
