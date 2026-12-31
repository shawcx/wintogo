"""Installation media: a USB drive that runs Windows Setup, as Rufus makes.

The ISO's files go onto one FAT32 partition, which any UEFI firmware boots
with Secure Boot on (NTFS would need an extra driver to boot from). Changes:

  * install.wim is split into install.swm, install2.swm... when it's too big
    for FAT32, which is Microsoft's own way of doing it and Setup reads it;
  * Setup's hardware checks are turned off in boot.wim's registry (LabConfig);
  * an answer file for first-time setup is added where Setup copies it into
    the Windows it installs. It only covers what happens after installing, so
    Setup still asks for the edition and the disk.
"""

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path, PurePosixPath

from . import customize, iso, wim
from .disks import human_size
from .target import MIB
from .util import WinToGoError, run

LABEL = "WINSETUP"
FAT32_MAX_FILE = (4 << 30) - 1
SPLIT_MIB = 3800
# sources\$OEM$\$$ is copied over C:\Windows of the installed system.
UNATTEND_PATH = "sources/$OEM$/$$/Panther/unattend.xml"
SYSTEM_HIVE = "/Windows/System32/config/SYSTEM"
# Files at least this big are copied one by one, with progress.
BIG_FILE = 32 * MIB
CHUNK = 1 * MIB
FLUSH_EVERY = 64 * MIB


def required_bytes(iso_path):
    """The drive size needed: the ISO's files plus FAT32's own overhead."""
    size = os.path.getsize(iso_path)
    return (size + size // 200) // MIB * MIB + 65 * MIB


def staging_bytes(iso_path, *, extract):
    """Room needed in the work directory for the changed copies of the images
    and, if the ISO can't be mounted, for its files."""
    size = os.path.getsize(iso_path)
    return size * (2 if extract else 1)


def prepare(root, editions, install_image, options, workdir, reporter):
    """Work out what goes onto the drive: {path on the drive: local file}.

    root holds the ISO's files and isn't modified; changed ones are made in
    workdir.
    """
    root, work = Path(root), Path(workdir)
    files = {p.relative_to(root).as_posix(): p for p in sorted(root.rglob("*")) if p.is_file()}
    if iso.find_file(root, "efi/boot") is None:
        raise WinToGoError("the ISO has no UEFI boot files (efi/boot)")

    if options.bypass_requirements and any(e.is_windows_11 for e in editions):
        boot_wim = iso.find_file(root, "sources/boot.wim")
        if boot_wim is None:
            raise WinToGoError("the ISO has no sources/boot.wim")
        files[boot_wim.relative_to(root).as_posix()] = _bypass_requirements(boot_wim, work)
        reporter.log("Setup won't check for a TPM, Secure Boot or enough memory")

    if options.wants_installer_unattend:
        arch = customize.WIM_ARCH_TO_UNATTEND.get(editions[0].arch, "amd64")
        unattend = work / "unattend.xml"
        unattend.write_text(customize.build_unattend(options, arch, installer=True), encoding="utf-8")
        files[UNATTEND_PATH] = unattend
        reporter.log("added an answer file for first-time setup")

    if install_image.stat().st_size > FAT32_MAX_FILE:
        name = PurePosixPath(install_image.relative_to(root).as_posix())
        del files[str(name)]
        for part in _split(install_image, work, reporter):
            files[str(name.with_name(part.name))] = part

    for name, path in files.items():
        if path.stat().st_size > FAT32_MAX_FILE:
            raise WinToGoError(f"{name} is too big for a FAT32 drive")
    return files


def _bypass_requirements(boot_wim, work):
    """A copy of boot.wim whose Setup skips the Windows 11 hardware checks."""
    copy = work / "boot.wim"
    shutil.copyfile(boot_wim, copy)
    index = wim.boot_index(copy) or 2
    hive_dir = Path(tempfile.mkdtemp(prefix="hive.", dir=work))
    wim.extract_paths(copy, index, [SYSTEM_HIVE], hive_dir)
    hive = next(hive_dir.iterdir())
    customize.bypass_requirements(hive)
    wim.replace_file(copy, index, hive, SYSTEM_HIVE)
    shutil.rmtree(hive_dir)
    return copy


def _split(install_image, work, reporter):
    if install_image.suffix.lower() == ".esd":
        # An ESD is one solid block of data, which can't be split.
        reporter.log(f"recompressing {install_image.name}, which can't be split as it is")
        whole = work / "install.wim"
        wim.export_wim(install_image, whole, reporter)
        install_image = whole
    else:
        whole = None
    reporter.log(f"splitting {install_image.name}, which is too big for FAT32")
    parts_dir = Path(tempfile.mkdtemp(prefix="split.", dir=work))
    wim.split_wim(install_image, parts_dir / "install.swm", SPLIT_MIB, reporter)
    if whole:
        whole.unlink()
    return sorted(parts_dir.iterdir())


def copy_files(files, target, reporter):
    """Copy {path on the drive: local file} onto target's FAT32 partition."""
    image = target.esp_mtools
    dirs = {str(d) for name in files for d in PurePosixPath(name).parents if str(d) != "."}
    # Sorted, a directory comes before what's in it.
    run(["mmd", "-i", image, *(f"::/{d}" for d in sorted(dirs))])

    sizes = {name: path.stat().st_size for name, path in files.items()}
    total = sum(sizes.values()) or 1
    done = 0

    def copied(n):
        nonlocal done
        done += n
        reporter.progress(done / total, f"{human_size(done)} of {human_size(total)}")

    small = defaultdict(list)
    for name in files:
        if sizes[name] < BIG_FILE:
            small[str(PurePosixPath(name).parent)].append(name)
    for directory, names in small.items():
        # mcopy names the copies after the local files, which are the same
        # except for the letter case FAT ignores.
        dest = "::/" if directory == "." else f"::/{directory}/"
        run(["mcopy", "-Q", "-o", "-i", image, *(files[n] for n in names), dest])
        copied(sum(sizes[n] for n in names))
    target.flush()
    for name in files:
        if sizes[name] >= BIG_FILE:
            _copy_big(files[name], image, name, target, copied)


def _copy_big(path, image, name, target, copied):
    """Feed one file to mcopy, flushing often so that the progress shown is
    what the drive has, not what's waiting in memory."""
    proc = subprocess.Popen(["mcopy", "-Q", "-o", "-i", image, "-", f"::/{name}"],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE)
    try:
        unflushed = 0
        with open(path, "rb") as f:
            while data := f.read(CHUNK):
                proc.stdin.write(data)
                copied(len(data))
                unflushed += len(data)
                if unflushed >= FLUSH_EVERY:
                    target.flush()
                    unflushed = 0
        proc.stdin.close()
    except BrokenPipeError:
        pass  # mcopy gave up; it says why below
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    error = proc.stderr.read().decode(errors="replace").strip()
    proc.stderr.close()
    with contextlib.suppress(BrokenPipeError):
        proc.stdin.close()
    # Reading from a pipe, mcopy can run out of space and still exit with 0.
    if proc.wait() != 0 or _size_on(image, name) != path.stat().st_size:
        raise WinToGoError(f"could not copy {name} onto the drive: {error or 'it is incomplete'}")
    target.flush()


def _size_on(image, name):
    """The size of a file on the FAT32 partition, from mdir's listing."""
    listing = run(["mdir", "-i", image, f"::/{name}"], check=False)
    m = re.search(r"\s(\d+)\s+\d{4}-\d\d-\d\d\s", listing)
    return int(m.group(1)) if m else None
