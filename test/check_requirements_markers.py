from pathlib import Path


REQUIRED_MARKER = 'sys_platform == "darwin"'
MACOS_ONLY_PACKAGES = {
    "pyobjc-core",
    "pyobjc-framework-Cocoa",
}


def main() -> None:
    requirements = Path("requirements.txt").read_text(encoding="utf-8").splitlines()
    found = set()

    for line in requirements:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        package = stripped.split("==", 1)[0].strip()
        if package not in MACOS_ONLY_PACKAGES:
            continue

        found.add(package)
        if ";" not in stripped:
            raise SystemExit(f"{package} is missing a platform marker")
        marker = stripped.split(";", 1)[1].strip()
        if marker != REQUIRED_MARKER:
            raise SystemExit(
                f"{package} marker must be {REQUIRED_MARKER!r}, got {marker!r}"
            )

    missing = MACOS_ONLY_PACKAGES - found
    if missing:
        raise SystemExit(f"missing macOS-only packages: {sorted(missing)}")

    print("requirements markers OK")


if __name__ == "__main__":
    main()
