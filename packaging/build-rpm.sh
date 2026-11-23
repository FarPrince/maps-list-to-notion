#!/bin/sh
# Builds the RPM from the committed tree (git HEAD): ./packaging/build-rpm.sh 1.0.0
# The result lands in dist/.
set -e
VERSION=${1:?usage: build-rpm.sh <version>}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TOP=$(mktemp -d)
trap 'rm -rf "$TOP"' EXIT
mkdir -p "$TOP/SOURCES" "$ROOT/dist"
git -C "$ROOT" archive --prefix="maps-notion-backup-$VERSION/" -o "$TOP/SOURCES/maps-notion-backup-$VERSION.tar.gz" HEAD
rpmbuild -bb --define "_topdir $TOP" --define "app_version $VERSION" "$ROOT/packaging/maps-notion-backup.spec"
cp "$TOP"/RPMS/noarch/*.rpm "$ROOT/dist/"
ls "$ROOT"/dist/*.rpm
