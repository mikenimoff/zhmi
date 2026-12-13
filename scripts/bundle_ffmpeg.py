#!/usr/bin/env python3
"""Bundle Homebrew FFmpeg, its dylib closure, licenses and corresponding sources."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile


ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
CACHE = BUILD / "third-party-cache"


def run(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def rpaths(binary):
    return re.findall(r"cmd LC_RPATH\s+cmdsize \d+\s+path (.+?) \(offset", run("otool", "-l", str(binary)))


def dependencies(binary):
    # otool -L includes a dylib's own install name, which isn't a dependency.
    identity = run("otool", "-D", str(binary)).splitlines()[1:]
    return [
        line.strip().split(" (compatibility", 1)[0]
        for line in run("otool", "-L", str(binary)).splitlines()[1:]
        if line.strip().split(" (compatibility", 1)[0] not in identity
    ]


def resolve_dependency(reference, binary, executable):
    def expand(path):
        return path.replace("@loader_path", str(binary.parent)).replace("@executable_path", str(executable.parent))

    candidates = [expand(reference)]
    if reference.startswith("@rpath/"):
        suffix = reference.removeprefix("@rpath/")
        candidates = [str(Path(expand(path)) / suffix) for path in rpaths(binary) + rpaths(executable)]
    for candidate in candidates:
        path = Path(candidate)
        if path.is_absolute() and path.is_file():
            return path.resolve()
    raise RuntimeError(f"Не удалось найти зависимость {reference} для {binary}")


def homebrew_root(binary):
    for parent in binary.parents:
        if (parent / ".brew").is_dir():
            return parent
    raise RuntimeError(f"Ожидалась установленная через Homebrew библиотека: {binary}")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_sources(roots, licenses, ffmpeg):
    """Use each installed bottle's recipe, not today's possibly newer formula."""
    source_dir = BUILD / "ffmpeg-sources"
    source_dir.mkdir(exist_ok=True)
    CACHE.mkdir(exist_ok=True)
    manifest = []
    archive_members = []
    for root in sorted(roots):
        recipes = list((root / ".brew").glob("*.rb"))
        if len(recipes) != 1:
            raise RuntimeError(f"Не найдена формула Homebrew: {root}")
        recipe = recipes[0]
        text = recipe.read_text()
        name = recipe.stem
        url = re.search(r'^  url "([^"]+)"', text, re.MULTILINE).group(1)
        revision = re.search(r'revision: "([0-9a-f]{40})"', text)
        expected = re.search(r'^  sha256 "([0-9a-f]{64})"', text, re.MULTILINE)
        print(f"Исходники {name} {root.name}", flush=True)
        if url.endswith(".git"):
            if not revision:
                raise RuntimeError(f"Нет фиксированной ревизии для {name}")
            commit = revision.group(1)
            archive = CACHE / f"{name}-{commit}.tar.gz"
            if not archive.exists():
                checkout = CACHE / f"{name}-git"
                run("git", "init", "-q", str(checkout))
                run("git", "-C", str(checkout), "fetch", "--depth=1", url, commit)
                if run("git", "-C", str(checkout), "rev-parse", "FETCH_HEAD") != commit:
                    raise RuntimeError(f"Ревизия {name} не совпадает")
                run("git", "-C", str(checkout), "archive", "--format=tar.gz",
                    f"--prefix={name}-{commit}/", f"--output={archive}", commit)
        else:
            if not expected:
                raise RuntimeError(f"Нет SHA-256 исходников {name}")
            extension = ".tar.bz2" if ".tar.bz2" in url else ".tar.xz" if ".tar.xz" in url else ".tar.gz"
            archive = CACHE / f"{name}-{root.name}{extension}"
            if not archive.exists() or sha256(archive) != expected.group(1):
                temporary = archive.with_suffix(archive.suffix + ".download")
                run("curl", "--fail", "--location", "--retry", "2", "--connect-timeout", "15",
                    "--max-time", "300", "--silent", "--show-error", "--proto", "=https",
                    "--proto-redir", "=https", "--output", str(temporary), url)
                if sha256(temporary) != expected.group(1):
                    raise RuntimeError(f"SHA-256 исходников {name} не совпадает")
                temporary.replace(archive)
        manifest.append({"name": name, "version": root.name, "source_url": url,
                         "revision": revision.group(1) if url.endswith(".git") else None,
                         "archive": archive.name, "sha256": sha256(archive)})
        archive_members.append((archive, f"archives/{archive.name}"))
        archive_members.append((recipe, f"recipes/{recipe.name}"))
        # Preserve notices even when Homebrew's bottle omits share/doc licenses.
        with tarfile.open(archive) as tar:
            for member in tar.getmembers():
                path = PurePosixPath(member.name)
                if not member.isfile() or path.is_absolute() or ".." in path.parts:
                    continue
                if not re.match(r"^(copying|licen[cs]e|notice|patents)([._-]|$)", path.name, re.IGNORECASE):
                    continue
                target = licenses / name / Path(*path.parts[1:])
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(tar.extractfile(member).read())
    manifest_path = source_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    config = source_dir / "ffmpeg-build.txt"
    config.write_text(run(str(ffmpeg), "-version") + "\n")
    readme = source_dir / "README.txt"
    readme.write_text(
        "Corresponding sources for FFmpeg and the libraries shipped with Zhmi.\n"
        "archives/ contains the exact upstream sources; recipes/ contains the installed Homebrew build recipes.\n"
        "The FFmpeg build configuration is in ffmpeg-build.txt. No upstream source changes were made by Zhmi.\n"
        "bundle_ffmpeg.py records the Mach-O install-name relocation performed for the app bundle.\n"
        "FFmpeg is a separate process distributed under GPL-3.0-or-later; other components retain their licenses.\n"
        "License texts are also included in Zhmi.app/Contents/Resources/ThirdPartyLicenses.\n"
    )
    for path in (manifest_path, config, readme, Path(__file__).resolve()):
        archive_members.append((path, path.name))
    with tarfile.open(BUILD / "zhmi-ffmpeg-sources.tar.gz", "w:gz") as tar:
        for path, name in archive_members:
            tar.add(path, arcname=f"zhmi-ffmpeg-sources/{name}")
    shutil.copy2(manifest_path, licenses / "manifest.json")
    shutil.copy2(readme, licenses / "README.txt")


def bundle(app):
    helpers = app / "Contents/Helpers"
    frameworks = app / "Contents/Frameworks"
    licenses = app / "Contents/Resources/ThirdPartyLicenses"
    for path in (helpers, frameworks, licenses):
        path.mkdir(parents=True, exist_ok=True)
    binaries = {}
    queue = []
    for name in ("ffmpeg", "ffprobe"):
        original = Path(os.environ.get(name.upper() + "_PATH") or shutil.which(name) or f"/opt/homebrew/bin/{name}").resolve()
        if not original.is_file():
            raise RuntimeError("Для сборки установите FFmpeg: brew install ffmpeg")
        binaries[original] = helpers / name
        queue.append((original, original))
    references = {}
    while queue:
        original, executable = queue.pop(0)
        resolved = {}
        for reference in dependencies(original):
            if reference.startswith(("/System/Library/", "/usr/lib/")):
                continue
            dependency = resolve_dependency(reference, original, executable)
            if dependency not in binaries:
                destination = frameworks / dependency.name
                if destination in binaries.values():
                    raise RuntimeError(f"Совпадают имена разных библиотек: {dependency.name}")
                binaries[dependency] = destination
                queue.append((dependency, executable))
            resolved[reference] = dependency
        references[original] = resolved
    collect_sources({homebrew_root(binary) for binary in binaries}, licenses, next(iter(binaries)))
    for original, destination in binaries.items():
        run("lipo", str(original), "-verify_arch", "arm64")
        shutil.copy2(original, destination)
        destination.chmod(0o755)
        edits = []
        if destination.suffix == ".dylib":
            edits += ["-id", f"@rpath/{destination.name}"]
        for reference, dependency in references[original].items():
            relative = os.path.relpath(binaries[dependency], destination.parent)
            edits += ["-change", reference, f"@loader_path/{relative}"]
        for path in rpaths(original):
            edits += ["-delete_rpath", path]
        if edits:
            # Keep the existing signature allocation while changing __LINKEDIT.
            # build_app.sh replaces the invalidated signature afterwards.
            run("install_name_tool", *edits, str(destination))
    print(f"Встроены FFmpeg, ffprobe и {len(binaries) - 2} библиотек.", flush=True)


if __name__ == "__main__":
    try:
        bundle(Path(sys.argv[1]).resolve())
    except (RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
