//! Semihosting de RISC-V: o programa pede console e arquivos à máquina que o
//! depura (`OpenOCD`) ou simula. Gerado por `riscv-tools debug-semihosting`.
//!
//! Sem um depurador que atenda, o `ebreak` gera a exceção de ponto de parada:
//! um programa que roda sozinho não inclui este módulo.

use core::ffi::CStr;
use core::fmt;

const SYS_OPEN: usize = 0x01;
const SYS_CLOSE: usize = 0x02;
const SYS_WRITEC: usize = 0x03;
const SYS_WRITE0: usize = 0x04;
const SYS_READ: usize = 0x06;
const SYS_EXIT_EXTENDED: usize = 0x20;
// Motivo `ADP_Stopped_ApplicationExit` da norma da Arm.
const APPLICATION_EXIT: usize = 0x20026;
// Modo `"rb"` da lista de modos de `SYS_OPEN`.
const MODE_READ_BINARY: usize = 1;

/// A chamada em si: a única parte que precisa de `unsafe`.
mod call {
    /// Executa a operação `operation` com o parâmetro `parameter`.
    pub(super) fn semihosting(operation: usize, parameter: usize) -> usize {
        let result: usize;
        // SAFETY: a sequência da norma não altera registradores além de `a0`,
        // e o hospedeiro só acessa a memória que o parâmetro descreve, válida
        // durante a chamada (os chamadores passam referências vivas).
        unsafe {
            core::arch::asm!(
                ".balign 16",
                ".option push",
                ".option norvc",
                "slli x0, x0, 0x1f",
                "ebreak",
                "srai x0, x0, 7",
                ".option pop",
                inlateout("a0") operation => result,
                in("a1") parameter,
                options(nostack),
            );
        }
        result
    }
}

/// Escreve um texto no console do hospedeiro.
pub fn write_str(text: &str) {
    // `SYS_WRITE0` pede um texto terminado em zero, então um zero do
    // próprio texto sai sozinho, por `SYS_WRITEC`.
    let mut buffer = [0_u8; 65];
    for (index, part) in text.as_bytes().split(|&byte| byte == 0).enumerate() {
        if index > 0 {
            let zero = 0_u8;
            call::semihosting(SYS_WRITEC, core::ptr::from_ref(&zero) as usize);
        }
        for chunk in part.chunks(buffer.len() - 1) {
            buffer[..chunk.len()].copy_from_slice(chunk);
            buffer[chunk.len()] = 0;
            call::semihosting(SYS_WRITE0, buffer.as_ptr() as usize);
        }
    }
}

/// O console do hospedeiro, para `write!` e `writeln!`.
#[derive(Debug, Default, Clone, Copy)]
pub struct Console;

impl fmt::Write for Console {
    fn write_str(&mut self, text: &str) -> fmt::Result {
        write_str(text);
        Ok(())
    }
}

/// Um arquivo do hospedeiro aberto para leitura, fechado ao sair do escopo.
#[derive(Debug)]
pub struct File {
    handle: usize,
}

impl File {
    /// Abre `path`, relativo à pasta de semihosting do hospedeiro.
    #[must_use]
    pub fn open(path: &CStr) -> Option<Self> {
        let block = [path.as_ptr() as usize, MODE_READ_BINARY, path.count_bytes()];
        let handle = call::semihosting(SYS_OPEN, block.as_ptr() as usize);
        (handle != usize::MAX).then_some(Self { handle })
    }

    /// Lê até encher `buffer` e devolve quantos bytes vieram.
    pub fn read(&mut self, buffer: &mut [u8]) -> usize {
        let block = [self.handle, buffer.as_mut_ptr() as usize, buffer.len()];
        // A resposta é o número de bytes que faltaram.
        let missing = call::semihosting(SYS_READ, block.as_ptr() as usize);
        buffer.len().saturating_sub(missing)
    }
}

impl Drop for File {
    fn drop(&mut self) {
        let block = [self.handle];
        call::semihosting(SYS_CLOSE, block.as_ptr() as usize);
    }
}

/// Encerra o programa com o código de saída `status`.
pub fn exit(status: usize) -> ! {
    let block = [APPLICATION_EXIT, status];
    loop {
        call::semihosting(SYS_EXIT_EXTENDED, block.as_ptr() as usize);
    }
}
