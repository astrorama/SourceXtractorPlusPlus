"""Emit the Fedora versions to use in the RPM workflow matrix."""

import json
import os
import re
import subprocess
import sys


BODHI_RELEASES_URL = "https://bodhi.fedoraproject.org/releases/?state=current&rows_per_page=100"
RELEASE_NUMBER = re.compile(r"[1-9][0-9]*")


def stable_releases():
    """Return supported Fedora Linux releases from Bodhi's current releases."""
    releases = set()
    page = 1
    while True:
        response = subprocess.check_output(
            ["curl", "-fsSL", "--retry", "3", "--max-time", "20", "--header", "Accept: application/json",
             f"{BODHI_RELEASES_URL}&page={page}"],
            text=True,
        )
        metadata = json.loads(response)
        for release in metadata["releases"]:
            version = release["version"]
            if release["id_prefix"] == "FEDORA" and release["state"] == "current" and RELEASE_NUMBER.fullmatch(version):
                releases.add(int(version))
        if page >= metadata["pages"]:
            break
        page += 1

    if not releases:
        raise ValueError("Bodhi returned no supported Fedora Linux releases")
    return sorted(releases)


if __name__ == "__main__":
    requested = os.environ.get("FEDORA_RELEASE", "")
    try:
        if requested and not RELEASE_NUMBER.fullmatch(requested):
            raise ValueError("The Fedora release override must be a release number such as 44")
        versions = [int(requested)] if requested else stable_releases()
    except (KeyError, OSError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Could not determine Fedora releases: {error}") from error

    print(f"Building for Fedora {', '.join(map(str, versions))}", file=sys.stderr)
    print(f"versions={json.dumps(versions)}")
