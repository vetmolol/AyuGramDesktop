"""Install runtime-compatible dependencies declared by exteraGram plugins."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path


MAX_REQUIREMENTS = 64
MAX_WHEELS = 256
MAX_WHEELHOUSE_BYTES = 100 * 1024 * 1024
MAX_EXPANDED_BYTES = 256 * 1024 * 1024
INSTALL_TIMEOUT_SECONDS = 180
_BINARY_SUFFIXES = {".pyd", ".so", ".dll", ".dylib"}
_DEPENDENCY_LAYOUT_VERSION = 2


def _split_requirement_string(value):
	parts = []
	current = []
	depth = 0
	quote = None
	escaped = False
	for character in value:
		if quote:
			current.append(character)
			if escaped:
				escaped = False
			elif character == "\\":
				escaped = True
			elif character == quote:
				quote = None
			continue
		if character in {"'", '"'}:
			quote = character
			current.append(character)
		elif character in "[(":
			depth += 1
			current.append(character)
		elif character in "])":
			depth = max(0, depth - 1)
			current.append(character)
		elif character == "," and depth == 0:
			part = "".join(current).strip()
			if part:
				if part[0] in "<>=!~" and parts:
					parts[-1] += "," + part
				else:
					parts.append(part)
			current = []
		else:
			current.append(character)
	part = "".join(current).strip()
	if part:
		if part[0] in "<>=!~" and parts:
			parts[-1] += "," + part
		else:
			parts.append(part)
	return parts


def normalize_requirements(value):
    if value is None or value == "":
        return []
    if isinstance(value, str):
        requirements = _split_requirement_string(value)
    elif isinstance(value, (list, tuple)):
        if any(not isinstance(part, str) for part in value):
            raise ValueError("Plugin requirements must be strings")
        requirements = [part.strip() for part in value if part.strip()]
    else:
        raise ValueError("Plugin requirements must be a list or comma-separated string")
    if len(requirements) > MAX_REQUIREMENTS:
        raise ValueError(f"A plugin may declare at most {MAX_REQUIREMENTS} requirements")

    try:
        from pip._vendor.packaging.requirements import Requirement
    except ImportError as error:
        raise RuntimeError("The configured Python 3.11 installation does not include pip") from error

    normalized = []
    for raw in requirements:
        if len(raw) > 256:
            raise ValueError("A plugin requirement is longer than 256 characters")
        try:
            requirement = Requirement(raw)
        except Exception as error:
            raise ValueError(f"Invalid plugin requirement {raw!r}: {error}") from error
        if requirement.url:
            raise ValueError("Direct URL and VCS dependencies are not supported; use a PyPI package name")
        normalized.append(str(requirement))
    return normalized


def _validate_wheel(wheel_path, supported_tags=None):
    try:
        from pip._vendor.packaging.utils import parse_wheel_filename
        from pip._vendor.packaging.tags import parse_tag, sys_tags
        _name, _version, _build, tags = parse_wheel_filename(wheel_path.name)
    except Exception:
        # Some Elyx publishers use `<name>-(<version>).whl` instead of the
        # PEP 427 filename form. Accept it only when the archive's own
        # METADATA and WHEEL records provide a valid identity and tags.
        tags = None
    supported_tags = set(sys_tags()) if supported_tags is None else set(supported_tags)
    if tags is not None and (not tags or not tags.intersection(supported_tags)):
        raise ValueError(
            f"Wheel is incompatible with this Python runtime: {wheel_path.name}")
    with zipfile.ZipFile(wheel_path) as archive:
        total_size = 0
        wheel_metadata = []
        package_metadata = []
        has_binary = False
        for info in archive.infolist():
            path = Path(info.filename)
            if "\\" in info.filename or path.is_absolute() or ".." in path.parts:
                raise ValueError(f"Unsafe path in dependency wheel {wheel_path.name}")
            total_size += info.file_size
            if total_size > MAX_WHEELHOUSE_BYTES:
                raise ValueError("A dependency wheel expands beyond the 100 MiB limit")
            if path.name == "WHEEL" and ".dist-info" in path.as_posix():
                wheel_metadata.append(archive.read(info).decode("utf-8", errors="replace"))
            if path.name == "METADATA" and ".dist-info" in path.as_posix():
                package_metadata.append(archive.read(info).decode("utf-8", errors="replace"))
            if path.suffix.lower() in _BINARY_SUFFIXES:
                has_binary = True
        if not wheel_metadata:
            raise ValueError(f"Missing WHEEL metadata in {wheel_path.name}")
        if tags is None:
            if len(package_metadata) != 1:
                raise ValueError(f"Missing unique package identity in {wheel_path.name}")
            fields = {}
            for line in package_metadata[0].splitlines():
                if ":" in line and not line[:1].isspace():
                    key, value = line.split(":", 1)
                    fields.setdefault(key.strip().lower(), value.strip())
            dist_info = next((Path(name).parent.name[:-10]
                for name in archive.namelist()
                if Path(name).name == "METADATA" and ".dist-info" in name), "")
            try:
                from pip._vendor.packaging.utils import canonicalize_name
                from pip._vendor.packaging.version import Version
                package_name = canonicalize_name(fields["name"])
                package_version = Version(fields["version"])
                info_name, info_version = dist_info.rsplit("-", 1)
                if canonicalize_name(info_name) != package_name \
                        or Version(info_version) != package_version:
                    raise ValueError("Package METADATA disagrees with dist-info path")
                if not wheel_path.name.casefold().endswith(
                        f"-({package_version}).whl".casefold()):
                    raise ValueError("Nonstandard wheel filename does not match package version")
            except Exception as error:
                raise ValueError(
                    f"Invalid dependency wheel {wheel_path.name}: {error}") from error
        metadata_tags = set()
        for text in wheel_metadata:
            tags_in_metadata = [parse_tag(line[5:].strip()) for line in text.splitlines()
                if line.startswith("Tag: ")]
            for value in tags_in_metadata:
                metadata_tags.update(value)
            if not tags_in_metadata:
                raise ValueError(f"Missing compatibility tags in {wheel_path.name}")
        if not metadata_tags or (tags is not None and not metadata_tags.issubset(tags)):
            raise ValueError(f"Wheel filename and metadata disagree for {wheel_path.name}")
        if not metadata_tags.intersection(supported_tags):
            raise ValueError(
                f"Wheel metadata is incompatible with this Python runtime: {wheel_path.name}")
        if has_binary and not any(
                tag.abi != "none" or tag.platform != "any"
                for tag in metadata_tags):
            raise ValueError(
                f"Binary extension in a universal pure-Python wheel {wheel_path.name}")
    return total_size


def install_bundled_wheels(wheel_dir, library_dir):
    """Install validated Elyx wheels into an isolated plugin library tree."""
    wheel_dir = Path(wheel_dir).resolve()
    library_dir = Path(library_dir).resolve()
    wheels = sorted(wheel_dir.glob("*.whl"), key=lambda path: path.name.casefold()) \
        if wheel_dir.is_dir() else []
    if len(wheels) > MAX_WHEELS:
        raise ValueError(f"A plugin may bundle at most {MAX_WHEELS} wheels")
    names = [wheel.name.casefold() for wheel in wheels]
    if len(names) != len(set(names)):
        raise ValueError("Bundled wheel filenames must be unique")
    validated = []
    total = 0
    for wheel in wheels:
        size = _validate_wheel(wheel)
        total += wheel.stat().st_size
        if total > MAX_WHEELHOUSE_BYTES:
            raise ValueError("Bundled wheels exceed the 100 MiB archive limit")
        digest = hashlib.sha256()
        with wheel.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        validated.append((wheel, size, digest.hexdigest()))
    if sum(size for _, size, _digest in validated) > MAX_EXPANDED_BYTES:
        raise ValueError("Bundled wheels expand beyond the 256 MiB limit")
    if not validated:
        return None
    library_dir.mkdir(parents=True, exist_ok=True)
    active_stems = set()
    for wheel, _size, digest in validated:
        stem = "wheel-" + digest
        active_stems.add(stem)
        destination = library_dir / stem
        if destination.is_dir():
            continue
        temporary = library_dir / ("." + stem + ".tmp-" + uuid.uuid4().hex)
        temporary.mkdir()
        try:
            with zipfile.ZipFile(wheel) as archive:
                for info in archive.infolist():
                    member = Path(info.filename)
                    if "\\" in info.filename or member.is_absolute() \
                            or ".." in member.parts or not member.parts:
                        raise ValueError(f"Unsafe path in bundled wheel {wheel.name}")
                    target = temporary.joinpath(*member.parts)
                    if not target.resolve().is_relative_to(temporary.resolve()):
                        raise ValueError(f"Unsafe path in bundled wheel {wheel.name}")
                    if info.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(info) as source, target.open("xb") as output:
                            shutil.copyfileobj(source, output, length=1024 * 1024)
            os.replace(temporary, destination)
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
    for child in library_dir.iterdir():
        if child.is_dir() and child.name not in active_stems and not child.name.startswith("."):
            shutil.rmtree(child, ignore_errors=True)
    return library_dir


def _run_pip(arguments, timeout=INSTALL_TIMEOUT_SECONDS):
    command = [sys.executable, "-m", "pip", *arguments]
    try:
        environment = os.environ.copy()
        environment["PIP_CONFIG_FILE"] = os.devnull
        environment.pop("PIP_EXTRA_INDEX_URL", None)
        environment["PIP_INDEX_URL"] = "https://pypi.org/simple"
        result = subprocess.run(command, text=True, capture_output=True,
            timeout=timeout, check=False, env=environment)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Dependency installation timed out") from error
    if result.returncode:
        output = (result.stderr or result.stdout).strip().splitlines()
        detail = "\n".join(output[-12:])
        raise RuntimeError("Could not install plugin dependencies:\n" + detail[-4000:])


def install_requirements(requirements, library_dir):
    """Resolve requirements together and atomically replace the shared libs tree."""
    requirements = sorted(set(normalize_requirements(requirements)), key=str.casefold)
    if not requirements:
        return
    library_dir = Path(library_dir).resolve()
    state_path = library_dir.parent / "dependency-state.json"
    from pip._vendor.packaging.tags import sys_tags
    runtime = {
        "layout": _DEPENDENCY_LAYOUT_VERSION,
        "implementation": getattr(sys.implementation, "cache_tag", None),
        "version": list(sys.version_info[:3]),
        "platform": sys.platform,
        "machine": platform.machine(),
        "tags": [str(tag) for tag in sys_tags()],
    }
    fingerprint = hashlib.sha256(json.dumps({
        "runtime": runtime,
        "requirements": requirements,
    }, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    if state.get("fingerprint") == fingerprint and library_dir.is_dir():
        path = str(library_dir)
        if path not in sys.path:
            sys.path.insert(0, path)
        return

    library_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_root = Path(tempfile.mkdtemp(prefix=".plugin-deps-", dir=library_dir.parent))
    wheels_dir = temporary_root / "wheels"
    staged_libs = temporary_root / "libs"
    wheels_dir.mkdir()
    staged_libs.mkdir()
    requirements_file = temporary_root / "requirements.txt"
    requirements_file.write_text("\n".join(requirements) + "\n", encoding="utf-8")
    backup_dir = library_dir.parent / (".libs-previous-" + uuid.uuid4().hex)
    moved_old = False
    installed_new = False
    temporary_state = state_path.with_name(state_path.name + ".tmp")
    try:
        _run_pip([
            "download", "--disable-pip-version-check", "--only-binary=:all:",
            "--timeout", "15", "--retries", "1",
            "--dest", str(wheels_dir), "--requirement", str(requirements_file),
        ])
        wheels = sorted(wheels_dir.glob("*.whl"))
        if not wheels:
            raise RuntimeError("PyPI returned no compatible pure-Python wheels")
        if len(wheels) > MAX_WHEELS:
            raise RuntimeError(f"Dependency resolution produced more than {MAX_WHEELS} wheels")
        wheelhouse_size = sum(path.stat().st_size for path in wheels)
        if wheelhouse_size > MAX_WHEELHOUSE_BYTES:
            raise RuntimeError("Plugin dependencies exceed the 100 MiB download limit")
        expanded_size = 0
        for wheel in wheels:
            expanded_size += _validate_wheel(wheel)
            if expanded_size > MAX_EXPANDED_BYTES:
                raise RuntimeError("Plugin dependencies expand beyond the 256 MiB limit")
        _run_pip([
            "install", "--disable-pip-version-check", "--no-index", "--no-deps",
            "--no-compile", "--target", str(staged_libs),
            *(str(path) for path in wheels),
        ])

        temporary_state.write_text(json.dumps({
            "fingerprint": fingerprint,
            "runtime": runtime,
            "requirements": requirements,
            "wheels": [path.name for path in wheels],
        }, indent=2) + "\n", encoding="utf-8")
        if library_dir.exists():
            os.replace(library_dir, backup_dir)
            moved_old = True
        os.replace(staged_libs, library_dir)
        installed_new = True
        os.replace(temporary_state, state_path)
        if moved_old:
            shutil.rmtree(backup_dir, ignore_errors=True)
        path = str(library_dir)
        if path not in sys.path:
            sys.path.insert(0, path)
    except Exception:
        if installed_new:
            shutil.rmtree(library_dir, ignore_errors=True)
        if moved_old and backup_dir.exists():
            os.replace(backup_dir, library_dir)
        raise
    finally:
        shutil.rmtree(temporary_root, ignore_errors=True)
        try:
            temporary_state.unlink()
        except FileNotFoundError:
            pass
