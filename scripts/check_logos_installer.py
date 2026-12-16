"""Check the current stable Logos MSI with the controller's download and validation code."""

import argparse
from pathlib import Path
import tempfile

from logos_desktop import artifacts, installer, msi, network


def latest_release():
    versions = network._fetch_faithlife_product_releases("Logos", "10", "stable")
    state = network.product_update_state("0.0", network.ProductLookup(tuple(versions), "ok"))
    if not state.actionable:
        raise artifacts.ArtifactError(state.message)
    msi.version(state.target)
    return state.target


def check(release):
    expectation = artifacts.MsiExpectation("Logos", release)
    expectation.validate()
    spec = artifacts.ArtifactSpec(
        installer.product_installer_url("Logos", "10", release),
        f"Logos_v{release}-x64.msi", "msi", msi_expectation=expectation,
    )
    with tempfile.TemporaryDirectory(prefix="logos-msi-check-") as directory:
        accepted = artifacts.acquire(spec, Path(directory).resolve())
        return f"Logos {release}: accepted {accepted.size} bytes, SHA-256 {accepted.sha256}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--resolve", action="store_true", help="Print the latest stable version only")
    selection.add_argument("--release", help="Check a specific four-part release from the vendor CDN")
    args = parser.parse_args()
    try:
        release = args.release if args.release is not None else latest_release()
        if args.resolve:
            print(release)
        else:
            print(check(release))
    except (artifacts.ArtifactError, ValueError) as error:
        raise SystemExit(f"Logos installer check failed: {error}") from None


if __name__ == "__main__":
    main()
