"""Define defaults for compiling test sources into ELF/bin/mif/hex.

A project's config.yaml overrides these under `isa:` / `toolchain:`.
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "toolchain": {
        "gcc": "riscv32-unknown-elf-gcc",
        "objcopy": "riscv32-unknown-elf-objcopy",
        # C library the tests link against: "none" (-nostdlib, a project
        # supplies what it needs through paths.syscalls) or "picolibc"
        # (the toolchain's own, for a GCC built with it).
        "libc": "none",
        # C++ on top of picolibc (`src.cc`, `src.cpp`): links libstdc++,
        # the C++ linker script and the objects that register the
        # unwind frames. Needs libc "picolibc" or a specs file made
        # with `cxx: true`, and a toolchain built with libstdc++.
        "cxx": False,
        # The g++ driver; by default the gcc one with g++ in its place.
        "gxx": None,
        # Extra flags for C++ sources only, such as ["-fno-exceptions",
        # "-fno-rtti"] for a smaller program.
        "cxx_options": [],
        # Extra flags for the C and assembly sources of a test (the test
        # and paths.sources), such as ["-DCONFIG_X=1"] or a warning
        # flag; never for the C++ test itself (see cxx_options) nor for
        # the boot memory.
        "cflags": [],
        # A GCC specs file (path relative to the project root) that
        # describes the platform: it includes picolibc.specs and adds
        # the memory map and the crt0 to use (see insper-riscv/Testes'
        # rv-fpga.specs). When set, tests are compiled as hosted
        # programs with `--specs=<file>` and link against the
        # toolchain's own crt0 and linker script, so paths.crt0 and
        # paths.linker_script are not needed, and `libc` is ignored.
        "specs": None,
        # Folder (relative to the project root) of the libraries made
        # on demand (`riscv-tools build-libs`). When set, a test whose
        # `-march` the image has no library for links against the
        # ones of this folder, which go before the image's.
        "libs_cache": None,
        # The generator of the image; by default `libs-build`.
        "libs_build": None,
        # The threading model of libstdc++, "single" or "posix"; by
        # default posix for a C++ project of FreeRTOS whose include
        # folders have the pthread.h of the port.
        "threads": None,
    },
    "isa": {
        "base": "i",  # always implied, never written in a test's header
        # Canonical order standard RISC-V extension letters get sorted
        # into before being appended to the base ISA string, so
        # "// RV32_EXT: A,M" and "// RV32_EXT: M,A" both normalize to
        # the same march string.
        "canonical_order": "MAFDQLCBJTPVNH",
    },
    "paths": {
        # All project-specific (paths inside the CONSUMING repo, not
        # this package), no sane generic default.
        "include_dir": None,
        # Optional: more -I folders after include_dir, relative to the
        # project root (the headers of a library the project builds).
        "include_dirs": [],
        # Optional: a project's own startup file and linker script.
        # Leave both unset with toolchain.specs, which selects the
        # toolchain's.
        "crt0": None,
        "linker_script": None,
        # Optional: source files (relative to the project root) compiled
        # into every test, for the parts of the runtime that are the
        # platform's own (for instance the _exit the toolchain's crt0
        # ends in, and the write function of stdout). Not the boot
        # memory.
        "sources": [],
        "build_dir": None,
        # Each holds one <name>/ folder per test (src.c under c_dir,
        # src.S under asm_dir), optionally with a golden.json for
        # "memory"-kind tests (see cli.discover_tests), no real/sim
        # split: a test's kind decides where it builds/runs (real
        # always; sim only for "unit"-kind, see cli.cmd_compile).
        "c_dir": None,
        "asm_dir": None,
    },
}
