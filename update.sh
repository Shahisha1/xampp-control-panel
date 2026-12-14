#!/usr/bin/env bash
# Update the XAMPP Control Panel in place.
#
# Usage:
#   update.sh            install the latest GitHub release
#   update.sh --check    only report whether a newer release exists
#   update.sh --source DIR   install from a local source tree
#

# The repository is public, so no sign-in is required. A token is still used
# when one is available, which avoids GitHub's anonymous rate limits.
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
RELEASE_JSON=""
RELEASE_TAG=""
RELEASE_VERSION=""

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

Update the XAMPP Control Panel to the latest GitHub release.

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
    local dir="$1" file version
    for file in "$dir/xampp_panel/__init__.py" \
                "$dir/xampp_control_panel.py"; do
        [ -f "$file" ] || continue
        version="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$file" \
            | head -n1)"
        if [ -n "$version" ]; then
            printf '%s' "$version"
            return 0
        fi
    done
    return 1
}

current_version() {
    local version
    version="$(version_of "$APP_DIR" || true)"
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
    [ -f "$dir/xampp_panel/__init__.py" ] \
        || die "missing the xampp_panel package in $dir"
    [ -f "$dir/install.sh" ] \
        || die "missing install.sh in $dir"
    [ -f "$dir/tests/test_app.py" ] \
        || die "missing tests in $dir"
}

validate_tree() {
    local dir="$1"
    say "Validating the new version"
    python3 -m py_compile "$dir/xampp_control_panel.py" \
        "$dir"/xampp_panel/*.py \
        || die "the new version does not compile"
    ( cd "$dir" && python3 -m unittest discover -s tests >/dev/null 2>&1 ) \
        || die "the new version failed its unit tests"
    for script in install.sh uninstall.sh update.sh; do
        [ -f "$dir/$script" ] || continue
        bash -n "$dir/$script" || die "$script has a syntax error"
    done
}

github_ready() {
    command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1
}

latest_release() {
    if [ -n "${GITHUB_TOKEN:-}" ]; then
        curl -fsSL \
            -H "Authorization: Bearer $GITHUB_TOKEN" \
            -H "Accept: application/vnd.github+json" \
            "https://api.github.com/repos/$REPO/releases/latest"
    elif github_ready; then
        gh api "repos/$REPO/releases/latest"
    else
        curl -fsSL "https://api.github.com/repos/$REPO/releases/latest"
    fi
}

json_tag() {
    python3 -c \
        'import json, sys; print(json.load(sys.stdin).get("tag_name", ""))'
}

download_asset() {
    local tag="$1" version="$2" dest="$3"
    local asset="xampp-control-panel-$version.zip"
    mkdir -p "$dest"

    if github_ready; then
        gh release download "$tag" --repo "$REPO" \
            --pattern "$asset" --dir "$dest" >/dev/null 2>&1 || return 1
    elif [ -n "${GITHUB_TOKEN:-}" ]; then
        local url
        url="$(printf '%s' "$RELEASE_JSON" | python3 -c '
import json, sys
name = sys.argv[1]
for asset in json.load(sys.stdin).get("assets", []):
    if asset.get("name") == name:
        print(asset.get("browser_download_url", ""))
        break
' "$asset")"
        [ -n "$url" ] || return 1
        curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" \
            -L "$url" -o "$dest/$asset" || return 1
    else
        curl -fsSL -L \
            "https://github.com/$REPO/releases/download/$tag/$asset" \
            -o "$dest/$asset" || return 1
    fi

    # `python3 -m zipfile` drops Unix permissions, so unzip is preferred.
    # Both paths end with a chmod pass to keep the install scripts runnable.
    if command -v unzip >/dev/null 2>&1; then
        unzip -q -o "$dest/$asset" -d "$dest" >/dev/null 2>&1 || return 1
    else
        python3 -m zipfile -e "$dest/$asset" "$dest" >/dev/null 2>&1 \
            || return 1
    fi
    find "$dest" -type f -name '*.sh' -exec chmod +x {} + 2>/dev/null || true
    local tree="$dest/xampp-control-panel-$version"
    if [ ! -f "$tree/xampp_control_panel.py" ]; then
        tree="$(find "$dest" -maxdepth 2 -name xampp_control_panel.py \
            -printf '%h\n' | head -n1)"
    fi
    [ -f "$tree/xampp_control_panel.py" ] || return 1
    printf '%s' "$tree"
}

download_branch() {
    local dest="$1"
    local archive="$dest/source.tar.gz"
    mkdir -p "$dest"

    if [ -n "${GITHUB_TOKEN:-}" ]; then
        curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" \
            "https://api.github.com/repos/$REPO/tarball/$BRANCH" \
            -o "$archive" \
            || die "download failed with GITHUB_TOKEN"
    elif github_ready; then
        gh api "repos/$REPO/tarball/$BRANCH" > "$archive" \
            || die "download failed through gh"
    else
        curl -fsSL \
            "https://codeload.github.com/$REPO/tar.gz/refs/heads/$BRANCH" \
            -o "$archive" \
            || die "download failed — check the network or the repository URL"
    fi

    tar -xzf "$archive" -C "$dest" --strip-components=1 \
        || die "could not unpack the downloaded archive"
}

current="$(current_version)"
say "Installed version: $current"

src=""

if [ -n "$SOURCE" ]; then
    [ -d "$SOURCE" ] || die "no such directory: $SOURCE"
    src="$(cd "$SOURCE" && pwd)"
elif [ -d "$HERE/.git" ]; then
    say "Pulling the latest changes in $HERE"
    git -C "$HERE" pull --ff-only \
        || die "git pull failed (local changes or no upstream?)"
    src="$HERE"
else
    if RELEASE_JSON="$(latest_release 2>/dev/null)"; then
        RELEASE_TAG="$(printf '%s' "$RELEASE_JSON" | json_tag)"
        RELEASE_VERSION="${RELEASE_TAG#v}"
    fi

    if [ -n "$RELEASE_VERSION" ]; then
        say "Latest release: $RELEASE_TAG"
        if ! is_newer "$RELEASE_VERSION" "$current"; then
            say "Available version: $RELEASE_VERSION"
            say "Already up to date."
            exit 0
        fi
        if [ "$CHECK_ONLY" -eq 1 ]; then
            say "Update available: $current -> $RELEASE_VERSION"
            exit 0
        fi

        TMP="$(mktemp -d "${TMPDIR:-/tmp}/xampp-panel-update.XXXXXX")"
        say "Downloading release $RELEASE_TAG"
        if ! src="$(download_asset "$RELEASE_TAG" "$RELEASE_VERSION" "$TMP")"; then
            warn "release asset unavailable, falling back to the $BRANCH branch"
            src=""
        fi
    fi

    if [ -z "$src" ]; then
        if [ -z "$TMP" ]; then
            TMP="$(mktemp -d "${TMPDIR:-/tmp}/xampp-panel-update.XXXXXX")"
        fi
        say "Downloading the latest version from $REPO ($BRANCH)"
        download_branch "$TMP"
        src="$TMP"
    fi
fi

check_tree "$src"
latest="$(version_of "$src")"
if [ -z "$latest" ] && [ -n "$RELEASE_VERSION" ]; then
    latest="$RELEASE_VERSION"
fi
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
