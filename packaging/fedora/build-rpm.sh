#!/usr/bin/env bash
set -euo pipefail

# Run inside Fedora. Optional local Git repositories avoid downloading sources again.
repo=$(cd -- "$(dirname -- "$0")/../.." && pwd)
revision=$(git -C "$repo" rev-parse HEAD)
topdir=$(realpath -m "${1:?Usage: build-rpm.sh RPM_TOPDIR}")
mkdir -p "$topdir/SOURCES"

dependency_version() {
  local version
  version=$(python3 "$repo/.github/scripts/dependency_version.py" "$1" "$2")
  printf '%s\n' "${version#version=}"
}

dependency_source() {
  local project=$1 version=$2 checkout=$3
  if [[ -z $checkout ]]; then
    checkout="$topdir/$project-$version"
    if [[ ! -d $checkout/.git ]]; then
      git clone --depth 1 --branch "$version" "https://github.com/astrorama/$project.git" "$checkout" >&2
    fi
  fi
  git -C "$checkout" archive --prefix="$project/" --output="$topdir/SOURCES/$project.tar.gz" "refs/tags/$version"
  git -C "$checkout" show "refs/tags/$version:CMakeLists.txt"
}

git -C "$repo" show "$revision:CMakeLists.txt" > "$topdir/SourceXtractorPlusPlus.cmake"
alexandria=$(dependency_version "$topdir/SourceXtractorPlusPlus.cmake" Alexandria)
dependency_source Alexandria "$alexandria" "${ALEXANDRIA_REPO:-}" > "$topdir/Alexandria.cmake"
elements=$(dependency_version "$topdir/Alexandria.cmake" Elements)
dependency_source Elements "$elements" "${ELEMENTS_REPO:-}" > /dev/null

version=$(sed -nE 's/^elements_project\(SourceXtractorPlusPlus ([0-9.]+) .*/\1/p' \
  "$topdir/SourceXtractorPlusPlus.cmake")
test -n "$version"
git -C "$repo" archive --prefix=SourceXtractorPlusPlus/ \
  --output="$topdir/SOURCES/SourceXtractorPlusPlus.tar.gz" "$revision"

spec="$repo/packaging/fedora/sourcextractor++.spec"
cp "$repo/packaging/fedora/boost-compat.patch" "$topdir/SOURCES/"
defines=(--define "_topdir $topdir" --define "sourcextractor_version $version"
  --define "alexandria_version $alexandria" --define "elements_version $elements")
dnf -y builddep "${defines[@]}" "$spec"
rpmbuild -ba "${defines[@]}" "$spec"
