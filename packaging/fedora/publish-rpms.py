"""Attach the smoke-tested Fedora RPMs to the GitHub Release that triggered CI."""

from contextlib import closing
import hashlib
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode


def request_json(host, path, data=None):
    if host not in ("api.github.com", "uploads.github.com"):
        raise ValueError(f"Unexpected GitHub API host: {host}")
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError("Expected an absolute GitHub API path")

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
        "User-Agent": "SourceXtractorPlusPlus Fedora RPM workflow",
        "X-GitHub-Api-Version": "2026-03-10",
    }
    if data is not None:
        headers["Content-Type"] = "application/octet-stream"
    method = "GET" if data is None else "POST"
    with closing(HTTPSConnection(host, timeout=60)) as connection:
        connection.request(method, path, body=data, headers=headers)
        with connection.getresponse() as response:
            if not 200 <= response.status < 300:
                raise OSError(f"GitHub returned HTTP {response.status} {response.reason} for {method} {path}")
            return json.load(response)


def existing_assets(resource):
    assets = {}
    page = 1
    while True:
        entries = request_json("api.github.com", f"{resource}?per_page=100&page={page}")
        assets.update((entry["name"], entry) for entry in entries)
        if len(entries) < 100:
            return assets
        page += 1


def publish(directory, versions, repository, release_id):
    if not versions:
        raise ValueError("No Fedora versions were built")

    packages = []
    for version in versions:
        matches = list(directory.glob(f"sourcextractor++-*-1.fc{version}.x86_64.rpm"))
        if len(matches) != 1 or not matches[0].is_file():
            raise ValueError(f"Expected exactly one release RPM for Fedora {version} in {directory}")
        packages.append(matches[0])

    resource = f"/repos/{repository}/releases/{release_id}/assets"
    assets = existing_assets(resource)
    pending = []
    for package in packages:
        asset = assets.get(package.name)
        if asset is None:
            pending.append(package)
        else:
            with package.open("rb") as contents:
                digest = f"sha256:{hashlib.file_digest(contents, 'sha256').hexdigest()}"
            if asset.get("state") != "uploaded" or asset.get("digest") != digest:
                raise ValueError(f"Release asset {package.name} already exists with different contents or state")
            print(f"Already uploaded {package.name}")

    for package in pending:
        query = urlencode({"name": package.name})
        print(f"Uploading {package.name}", flush=True)
        asset = request_json("uploads.github.com", f"{resource}?{query}", package.read_bytes())
        print(f"Uploaded {asset['browser_download_url']}")


if __name__ == "__main__":
    try:
        publish(Path(sys.argv[1]), json.loads(os.environ["FEDORA_VERSIONS"]),
                os.environ["GITHUB_REPOSITORY"], os.environ["RELEASE_ID"])
    except (HTTPException, KeyError, OSError, ValueError) as error:
        raise SystemExit(f"Could not publish Fedora RPMs: {error}") from error
