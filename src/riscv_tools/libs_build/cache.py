"""O cache de bibliotecas geradas, uma pasta por chave, com trava."""

import fcntl
import shutil
import tempfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from riscv_tools.libs_build.key import LibsBuildError

# Os problemas de uma pasta que deveria ser a de uma chave.
Check = Callable[[Path], list[str]]


class Cache:
    """Uma pasta de bibliotecas geradas.

    Parameters
    ----------
    root : Path
        A pasta, criada na primeira escrita.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def folder_of(self, name: str) -> Path:
        """Nomeia a pasta de uma entrada.

        Parameters
        ----------
        name : str
            O nome de pasta de uma chave.

        Returns
        -------
        Path
            A pasta, que pode não existir.
        """
        return self.root / name

    def lookup(self, name: str, check: Check) -> Path | None:
        """Procura uma entrada e a confere.

        Parameters
        ----------
        name : str
            O nome de pasta de uma chave.
        check : Check
            Dá os problemas da pasta, uma lista vazia quando não há.

        Returns
        -------
        Path or None
            A pasta quando ela não tem problema, None caso contrário.
        """
        folder = self.folder_of(name)
        if not folder.is_dir():
            return None
        try:
            problems = check(folder)
        except OSError:
            # Outro processo trocou a pasta durante a conferência.
            return None
        return None if problems else folder

    @contextmanager
    def locked(self, name: str) -> Generator[None]:
        """Segura a trava de uma entrada para um só processo a gerar.

        Parameters
        ----------
        name : str
            O nome de pasta de uma chave.

        Yields
        ------
        None
            Enquanto a trava está presa. Os demais da mesma chave
            esperam.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / f".{name}.lock"
        with path.open("a", encoding="utf-8") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)

    def scratch(self) -> Path:
        """Cria no cache uma pasta vazia para uma geração.

        Returns
        -------
        Path
            A pasta, no mesmo sistema de arquivos das finais, para que
            renomeá-la para o lugar seja atômico.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=".tmp-", dir=self.root))

    def publish(self, name: str, scratch: Path, check: Check) -> Path:
        """Confere uma pasta gerada e a coloca no lugar.

        Parameters
        ----------
        name : str
            O nome de pasta da chave.
        scratch : Path
            A pasta que o gerador escreveu.
        check : Check
            Dá os problemas da pasta.

        Returns
        -------
        Path
            A pasta da chave.

        Raises
        ------
        LibsBuildError
            A pasta tem algum problema.
        """
        problems = check(scratch)
        if problems:
            raise LibsBuildError(
                "the generator left a folder that is not the one asked "
                "for: " + "; ".join(problems)
            )
        final = self.folder_of(name)
        if final.exists():
            self._swap(scratch, final)
        else:
            scratch.rename(final)
        return final

    def _swap(self, scratch: Path, final: Path) -> None:
        """Substitui uma pasta sem removê-la sob o próprio nome."""
        old = Path(tempfile.mkdtemp(prefix=".old-", dir=self.root))
        final.rename(old / final.name)
        try:
            scratch.rename(final)
        except OSError:
            (old / final.name).rename(final)
            raise
        finally:
            shutil.rmtree(old)
