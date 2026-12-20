"""A trava de uma placa, com exclusão, dono e o arquivo legado."""

import json
import os
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from support import check_equal

from riscv_tools.board import BoardBusyError, BoardError, BoardLock
from riscv_tools.board.lock import is_free, read_owner
from riscv_tools.process import start_tool

HOLDER = (
    "import fcntl,sys,time;f=open(sys.argv[1],'a');"
    "fcntl.flock(f,fcntl.LOCK_EX);print('held',flush=True);time.sleep(30)"
)


def test_the_lock_records_its_owner_and_clears_it(tmp_path: Path) -> None:
    """Enquanto presa, o arquivo cita o dono e depois fica vazio."""
    path = tmp_path / "de0cv-ws.lock"
    with BoardLock(path):
        owner = read_owner(path)
        if owner is None:
            pytest.fail("no owner recorded")
        check_equal(owner.pid > 0, True, "pid")
        check_equal(is_free(path), False, "held")
    check_equal(read_owner(path), None, "cleared")
    check_equal(is_free(path), True, "free")


def test_a_second_taker_fails_naming_the_owner(tmp_path: Path) -> None:
    """Trava ocupada lança BoardBusyError com o dono registrado."""
    path = tmp_path / "board.lock"
    with (
        BoardLock(path),
        pytest.raises(BoardBusyError, match="held by") as raised,
    ):
        BoardLock(path).acquire()
    check_equal(raised.value.case, 9, "case")


@contextmanager
def plain_flock_holder(path: Path, seconds: int) -> Generator[None]:
    """Segura o arquivo com um flock simples, como os agentes."""
    code = HOLDER.replace("time.sleep(30)", f"time.sleep({seconds})")
    with start_tool(
        [sys.executable, "-c", code, str(path)],
        stdout=subprocess.PIPE,
        text=True,
    ) as holder:
        if holder.stdout is None:
            pytest.fail("no pipe")
        holder.stdout.readline()
        try:
            yield
        finally:
            holder.kill()


def test_a_plain_flock_holder_is_respected(tmp_path: Path) -> None:
    """Um `flock` simples dos agentes também bloqueia a trava."""
    path = tmp_path / "de0cv-laptop.lock"
    with plain_flock_holder(path, 30):
        with pytest.raises(BoardBusyError, match="did not record itself"):
            BoardLock(path).acquire()
        check_equal(is_free(path), False, "busy")
    check_equal(is_free(path), True, "free after the holder died")


def test_the_wait_ends_when_the_lock_is_released(tmp_path: Path) -> None:
    """Com espera, a trava é obtida quando o dono a solta."""
    path = tmp_path / "board.lock"
    with plain_flock_holder(path, 1), BoardLock(path, wait_s=10, poll_s=0.2):
        written = json.loads(path.read_text())
        check_equal(written["pid"] > 0, True, "taken after the wait")


def test_looking_at_a_missing_lock_creates_nothing(tmp_path: Path) -> None:
    """O `board doctor` só olha e nenhum arquivo de trava surge."""
    path = tmp_path / "de0cv-ws.lock"
    check_equal(is_free(path), True, "free")
    check_equal(path.exists(), False, "not created")


def test_a_symlink_in_place_of_the_lock_is_refused(tmp_path: Path) -> None:
    """Um link plantado nunca tem o alvo truncado nem escrito."""
    target = tmp_path / "victim"
    target.write_text("keep me")
    path = tmp_path / "de0cv-ws.lock"
    path.symlink_to(target)
    with pytest.raises(BoardError, match="not a regular file"):
        BoardLock(path).acquire()
    with pytest.raises(BoardError, match="not a regular file"):
        is_free(path)
    check_equal(target.read_text(), "keep me", "target")


def test_a_fifo_in_place_of_the_lock_is_refused(tmp_path: Path) -> None:
    """Só um arquivo comum serve de trava."""
    path = tmp_path / "de0cv-ws.lock"
    os.mkfifo(path)
    with pytest.raises(BoardError, match="not a regular file"):
        BoardLock(path).acquire()


def test_the_owner_is_not_read_through_a_link(tmp_path: Path) -> None:
    """Um link plantado não mostra o conteúdo de outro arquivo."""
    target = tmp_path / "other.lock"
    with BoardLock(target):
        path = tmp_path / "de0cv-ws.lock"
        path.symlink_to(target)
        check_equal(read_owner(path), None, "link")


def test_the_owner_is_not_read_from_a_fifo(tmp_path: Path) -> None:
    """Um FIFO não é aberto para leitura, o que bloquearia."""
    path = tmp_path / "de0cv-ws.lock"
    os.mkfifo(path)
    check_equal(read_owner(path), None, "fifo")
