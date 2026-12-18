"""What the compile of a test adds to its line for the libraries."""

import functools
from pathlib import Path
from typing import Any

from riscv_tools.libs_build.cache import Cache
from riscv_tools.libs_build.generate import BUILDER, run_builder
from riscv_tools.libs_build.image import toolchain_prefix
from riscv_tools.libs_build.resolve import (
    Libraries,
    header_flags,
    link_flags,
    resolve,
)
from riscv_tools.multilib.toolchain import Toolchain, readelf_of


@functools.cache
def _libraries(
    gcc: str, request: tuple[str, str], cache: str, builder: str
) -> Libraries:
    """Resolve the libraries of one request once per process.

    Parameters
    ----------
    gcc : str
        The driver.
    request : tuple of (str, str)
        The `-march` and `-mabi` values.
    cache : str
        The cache folder.
    builder : str
        The generator of the image.

    Returns
    -------
    Libraries
        The key and the folder, if any.
    """
    return resolve(
        Toolchain(gcc, readelf_of(gcc)),
        toolchain_prefix(gcc),
        request,
        Cache(Path(cache)),
        run_builder(builder),
    )


def library_flags(
    toolchain_cfg: dict[str, Any], march: str, abi: str, cxx: bool
) -> list[str]:
    """Give the options of the generated libraries a test needs.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        The project's `toolchain:` config section; `libs_cache` is the
        cache folder (absolute) and `libs_build` names the generator.
    march : str
        The `-march` value of the test.
    abi : str
        The `-mabi` value of the test.
    cxx : bool
        True for a C++ test, which also needs the headers.

    Returns
    -------
    list of str
        Nothing without `libs_cache` or when the image has the variant,
        otherwise `-isystem` (C++ only), `-B` and `-L` of the folder.
    """
    cache = toolchain_cfg.get("libs_cache")
    if not cache:
        return []
    builder = str(toolchain_cfg.get("libs_build") or BUILDER)
    found = _libraries(
        str(toolchain_cfg["gcc"]), (march, abi), str(cache), builder
    )
    return [*(header_flags(found) if cxx else []), *link_flags(found)]
