"""Defaults to build and run the ACT4 architectural certification.

Overridden under `act:` in a project's config.yaml.
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "act": {
        # vendor/riscv-arch-test, the ACT4 framework itself, a pinned
        # git submodule (see AGENTS.md: "config/*/ci.yaml plus each
        # run_cmd.txt"), relative to the project root.
        "vendor_dir": "vendor/riscv-arch-test",
        # This project's own ACT4 target config (test_config.yaml),
        # project-specific, no sane default.
        "target_config": None,
        # Comma-separated extension list forwarded to ACT4's own
        # `make ... EXTENSIONS=`.
        "extensions": "I,M",
        # `make`'s own -j equivalent (0 = auto-detect CPU count, ACT4's
        # own default; see vendor/riscv-arch-test/Makefile: JOBS).
        "jobs": 0,
        # Merged on top of sim.parameters (see certify.run_suite), empty
        # by default, since most of sim.parameters (INSTR_FILE,
        # boot_memory_addr_width, ...) is exactly what ACT4 wants too.
        # Only needed to override something ACT4's own, bigger images
        # actually need different (typically instr_addr_width/
        # data_addr_width sized to real hardware's actual instruction
        # memory/data memory budget, too small for an official
        # architectural test's own combinatorial coverage); see a
        # project's own config.yaml for whether/how it uses this.
        "sim_parameters": {},
        # Tests that rewrite their own code run from a variant of the
        # target whose linker script puts the body of the test in
        # writable memory (see certify.core.suite_elfs): the ELF names,
        # the variant's test_config.yaml and the extensions it builds
        # (the target's own when empty). Without data_tests the run uses
        # the target alone.
        "data_tests": [],
        "data_target_config": None,
        "data_extensions": None,
    },
}
