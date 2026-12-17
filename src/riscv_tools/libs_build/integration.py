"""What the compile of a test adds to its line for the libraries."""

import functools
from pathlib import Path
from typing import Any

from riscv_tools.libs_build.cache import Cache
from riscv_tools.libs_build.generate import BUILDER, run_builder
from riscv_tools.libs_build.image import toolchain_prefix
from riscv_tools.libs_build.resolve import link_flags, resolve
from riscv_tools.multilib.toolchain import Toolchain, readelf_of


@functools.cache
def _flags(
    gcc: str, request: tuple[str, str], cache: str, builder: str
) -> tuple[str, ...]:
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
    tuple of str
        The link options.
    """
    found = resolve(
        Toolchain(gcc, readelf_of(gcc)),
        toolchain_prefix(gcc),
        request,
        Cache(Path(cache)),
        run_builder(builder),
    )
    return tuple(link_flags(found))


def library_flags(
    toolchain_cfg: dict[str, Any], march: str, abi: str
) -> list[str]:
    """Give the `-L` of the generated libraries a test needs.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        The project's `toolchain:` config section; `libs_cache` is the
        cache folder (absolute) and `libs_build` names the generator.
    march : str
        The `-march` value of the test.
    abi : str
        The `-mabi` value of the test.

    Returns
    -------
    list of str
        Nothing without `libs_cache` or when the image has the variant,
        otherwise `-L<folder>`, to go before the libraries of the image.
    """
    cache = toolchain_cfg.get("libs_cache")
    if not cache:
        return []
    builder = str(toolchain_cfg.get("libs_build") or BUILDER)
    return list(
        _flags(str(toolchain_cfg["gcc"]), (march, abi), str(cache), builder)
    )
