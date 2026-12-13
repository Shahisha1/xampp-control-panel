#!/usr/bin/env bash
# Update the XAMPP Control Panel in place.
#
# Usage:
#   update.sh            download/pull the latest version, validate, install
#   update.sh --check    only report whether a newer version exists
#   update.sh --source DIR   install from a local source tree
#
# A private repository needs either `gh auth login` or GITHUB_TOKEN.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${XAMPP_PANEL_APP_DIR:-$HOME/.local/share/xampp-control-panel}"
REPO="${XAMPP_PANEL_REPO:-Shahisha1/xampp-control-panel}"
BRANCH="${XAMPP_PANEL_BRANCH:-main}"

TMP=""
SOURCE=""
CHECK_ONLY=0
ASSUME_YES=0
NO_RESTART=0

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

cleanup() {
    if [ -n "$TMP" ] && [ -d "$TMP" ]; then
        rm -rf "$TMP"
    fi
}
trap cleanup EXIT

usage() {
    cat <<EOF
Usage: $(basename "$0") [options]

Update the XAMPP Control Panel to the latest version.

Options:
  --check          Only report whether a newer version exists
  --source DIR     Install from a local source tree (offline/development)
  -y, --yes        Do not ask for confirmation
  --no-restart     Do not restart a running panel
  -h, --help       Show this help
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --check) CHECK_ONLY=1 ;;
        --source)
            shift
            [ $# -gt 0 ] || die "--source needs a directory"
            SOURCE="$1"
            ;;
        -y|--yes) ASSUME_YES=1 ;;
        --no-restart) NO_RESTART=1 ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (try --help)" ;;
    esac
    shift
done

version_of() {
    sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1/xampp_control_panel.py" \
        2>/dev/null | head -n1
}

current_version() {
    local version
    version="$(version_of "$APP_DIR")"
    printf '%s' "${version:-0.0.0}"
}

is_newer() {
    [ "$1" != "$2" ] || return 1
    [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n1)" = "$1" ]
}

check_tree() {
    local dir="$1"
    [ -f "$dir/xampp_control_panel.py" ] \
        || die "not a control panel source tree: $dir"
    [ -f "$dir/install.sh" ] \
        || die "missing install.sh in $dir"
    [ -f "$dir/tests/test_app.py" ] \
        || die "missing tests in $dir"
}

validate_tree() {
    local dir="$1"
    say "Validating the new version"
    python3 -m py_compile "$dir/xampp_control_panel.py" \
        || die "the new version does not compile"
    ( cd "$dir" && python3 -m unittest discover -s tests >/dev/null 2>&1 ) \
        || die "the new version failed its unit tests"
    for script in install.sh uninstall.sh update.sh; do
        [ -f "$dir/$script" ] || continue
        bash -n "$dir/$script" || die "$script has a syntax error"
    done
}

download_latest() {
    local dest="$1"
    local archive="$dest/source.tar.gz"
    mkdir -p "$dest"

    if [ -n "${GITHUB_TOKEN:-}" ]; then
        curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" \
            "https://api.github.com/repos/$REPO/tarball/$BRANCH" \
            -o "$archive" \
            || die "download failed with GITHUB_TOKEN"
    elif command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
        gh api "repos/$REPO/tarball/$BRANCH" > "$archive" \
            || die "download failed through gh"
    else
        curl -fsSL \
            "https://codeload.github.com/$REPO/tar.gz/refs/heads/$BRANCH" \
            -o "$archive" \
            || die "download failed — private repository? run 'gh auth login' or set GITHUB_TOKEN"
    fi

    tar -xzf "$archive" -C "$dest" --strip-components=1 \
        || die "could not unpack the downloaded archive"
}

current="$(current_version)"
say "Installed version: $current"

if [ -n "$SOURCE" ]; then
    [ -d "$SOURCE" ] || die "no such directory: $SOURCE"
    src="$(cd "$SOURCE" && pwd)"
elif [ -d "$HERE/.git" ]; then
    say "Pulling the latest changes in $HERE"
    git -C "$HERE" pull --ff-only \
        || die "git pull failed (local changes or no upstream?)"
    src="$HERE"
else
    TMP="$(mktemp -d "${TMPDIR:-/tmp}/xampp-panel-update.XXXXXX")"
    say "Downloading the latest version from $REPO ($BRANCH)"
    download_latest "$TMP"
    src="$TMP"
fi

check_tree "$src"
latest="$(version_of "$src")"
[ -n "$latest" ] || die "could not read the version from $src"
say "Available version: $latest"

if ! is_newer "$latest" "$current"; then
    say "Already up to date."
    exit 0
fi

if [ "$CHECK_ONLY" -eq 1 ]; then
    say "Update available: $current -> $latest"
    exit 0
fi

validate_tree "$src"

if [ "$ASSUME_YES" -eq 0 ]; then
    printf 'Install %s over %s? [Y/n] ' "$latest" "$current"
    read -r answer
    case "${answer:-y}" in
        y|Y|yes|YES) ;;
        *) echo "Cancelled."; exit 1 ;;
    esac
fi

backup="$APP_DIR.bak"
rm -rf "$backup"
if [ -d "$APP_DIR" ]; then
    cp -a "$APP_DIR" "$backup"
fi

say "Installing $latest"
if ! ( cd "$src" && ./install.sh --no-privileges ); then
    warn "installation failed, restoring the previous version"
    rm -rf "$APP_DIR"
    [ -d "$backup" ] && mv "$backup" "$APP_DIR"
    die "update failed; the previous version was restored"
fi
rm -rf "$backup"

say "Updated to $latest"

# Older versions installed an extra "XAMPP localhost" menu entry. Drop it.
data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
rm -f "$data_home/applications/xampp-localhost.desktop"
update-desktop-database "$data_home/applications" >/dev/null 2>&1 || true

if [ "$NO_RESTART" -eq 0 ] \
   && pgrep -f '^python3 .*xampp_control_panel\.py' >/dev/null 2>&1; then
    say "Restarting the panel"
    pkill -f '^python3 .*xampp_control_panel\.py' 2>/dev/null || true
    sleep 0.6
    if command -v xampp-control-panel >/dev/null 2>&1; then
        setsid xampp-control-panel >/dev/null 2>&1 &
    fi
fi

say "Done."
