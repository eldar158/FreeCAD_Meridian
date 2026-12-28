# SPDX-License-Identifier: LGPL-2.1-or-later
"""Build and run the pinned Linux kernel and FreeCAD together under Pixi."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REV = (HERE / "occt-revision").read_text().strip()
if not re.fullmatch("[0-9a-f]{40}", REV):
    raise SystemExit("Invalid OCCT revision")

WORK = ROOT / "build" / "meridian" / REV
SRC = WORK / "source"
PREFIX = WORK / "kernel"
APP = WORK / "freecad"
REMOTE = "https://github.com/eldar158/OCCT_Meridian.git"


def output(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def fetch():
    if not SRC.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        run("git", "clone", "--no-checkout", "--single-branch", "--branch", "main", REMOTE, SRC)
        run("git", "-C", SRC, "checkout", "--detach", REV)
    if (not (SRC / ".git").is_dir()
            or output("git", "-C", SRC, "rev-parse", "HEAD") != REV
            or output("git", "-C", SRC, "status", "--porcelain")):
        raise SystemExit(f"Expected a clean OCCT checkout at {REV}. Inspect {SRC}")
    print(f"OCCT {REV} in {SRC}", flush=True)


def build(jobs):
    fetch()
    run("git", "submodule", "update", "--init", "--recursive")
    env = Path(os.environ["CONDA_PREFIX"])
    for flag in ("CFLAGS", "CXXFLAGS", "DEBUG_CFLAGS", "DEBUG_CXXFLAGS"):
        os.environ[flag] = ""
    kernel = WORK / "occt"
    run("cmake", "-S", SRC, "-B", kernel, "-G", "Ninja",
        "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_C_COMPILER=clang", "-DCMAKE_CXX_COMPILER=clang++",
        f"-DCMAKE_INSTALL_PREFIX={PREFIX}", f"-DCMAKE_PREFIX_PATH={env}",
        "-DINSTALL_DIR_LIB:STRING=lib", "-DINSTALL_DIR_CMAKE:STRING=lib/cmake/opencascade",
        "-DUSE_RAPIDJSON=ON", f"-D3RDPARTY_RAPIDJSON_INCLUDE_DIR={env / 'include'}",
        f"-D3RDPARTY_FREETYPE_INCLUDE_DIR_ft2build={env / 'include/freetype2'}",
        f"-D3RDPARTY_FREETYPE_INCLUDE_DIR_freetype2={env / 'include/freetype2'}",
        f"-D3RDPARTY_FREETYPE_LIBRARY={env / 'lib/libfreetype.so'}")
    run("cmake", "--build", kernel, "--parallel", str(jobs))
    run("cmake", "--install", kernel)
    run("cmake", "--preset", "conda-linux-release", "-B", APP,
        "-DMERIDIAN_OCCT=ON", "-DOCCT_CMAKE_FALLBACK=OFF",
        f"-DOpenCASCADE_DIR={PREFIX / 'lib/cmake/opencascade'}",
        f"-DOCC_INCLUDE_DIR={PREFIX / 'include/opencascade'}",
        f"-DOCC_LIBRARY_DIR={PREFIX / 'lib'}", f"-DCMAKE_BUILD_RPATH={PREFIX / 'lib'}")
    run("cmake", "--build", APP, "--parallel", str(jobs))


def check():
    module = APP / "Mod/Part/Part.so"
    if not module.is_file():
        raise SystemExit("Build Meridian first. Part was not found.")
    libs = output("ldd", module)
    loaded = set()
    for line in libs.splitlines():
        name, sep, location = line.strip().partition(" => ")
        if not sep or not name.startswith("libTK"):
            continue
        path = Path(location.rsplit(" (", 1)[0]).resolve()
        if path.parent != (PREFIX / "lib").resolve() or not path.is_file():
            raise SystemExit(f"Unexpected OCCT library {line.strip()}")
        loaded.add(name.split(".so")[0])
    if not {"libTKFillet", "libTKShHealing", "libTKernel"} <= loaded:
        raise SystemExit(f"Missing OCCT dependencies for {module}")
    print(f"Verified {len(loaded)} OCCT libraries from {PREFIX}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("fetch", "build", "check", "run", "cmd"))
    parser.add_argument("-j", "--jobs", type=int, default=4)
    launch = len(sys.argv) > 1 and sys.argv[1] in ("run", "cmd")
    args = parser.parse_args(sys.argv[1:2] if launch else None)
    if args.jobs < 1:
        parser.error("Choose a positive job count")
    if args.action == "fetch":
        fetch()
        return
    if sys.platform != "linux" or not os.environ.get("CONDA_PREFIX"):
        parser.error("Use pixi run python contrib/meridian/meridian.py on Linux")
    if args.action == "build":
        build(args.jobs)
    paths = [str(PREFIX / "lib"), str(APP / "lib"), str(Path(os.environ["CONDA_PREFIX"]) / "lib")]
    if os.environ.get("LD_LIBRARY_PATH"):
        paths.append(os.environ["LD_LIBRARY_PATH"])
    os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(paths)
    check()
    if args.action in ("run", "cmd"):
        exe = APP / "bin" / ("FreeCAD" if args.action == "run" else "FreeCADCmd")
        os.execv(exe, [str(exe), *sys.argv[2:]])


if __name__ == "__main__":
    main()
