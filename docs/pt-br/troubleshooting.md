# Solução de problemas

🌐 [Português](troubleshooting.md) · [English](../en/troubleshooting.md)

## 1. O `./rt` não roda

| Sintoma | Causa | O que fazer |
| :--- | :--- | :--- |
| `docker: command not found` ou `permission denied` no socket | O Docker não está instalado ou o seu usuário não o usa | Instale o Docker e adicione o usuário ao grupo `docker`, depois abra uma sessão nova |
| `pull access denied` ou falha ao baixar a imagem | Sem rede ou sem acesso ao `ghcr.io` | Confira a rede; a imagem `ghcr.io/insper-riscv/dev_tools` é pública, e `RISCV_TOOLS_IMAGE` troca a imagem usada |

## 2. O `project doctor` falha

O `doctor` imprime uma linha por verificação, com `ok`, `FAILED` ou `warning`.

| Linha | Causa | O que fazer |
| :--- | :--- | :--- |
| `FAILED` numa ferramenta do Quartus | O Quartus não está na pasta esperada | Instale o Quartus Prime Lite em `/opt/altera_lite`, ou aponte `QUARTUS_ROOT` e `QUARTUS_VERSION` para a instalação |
| `FAILED` num arquivo da plataforma | O projeto está incompleto ou foi movido | Rode o comando na pasta do projeto, onde está o `project.yaml` |
| `warning` no cabo JTAG | Nenhum USB-Blaster visível | Confira o cabo USB, a alimentação da placa e as regras `udev` do USB-Blaster; o aviso não impede o `build` |

## 3. Erros de comando

| Mensagem | Causa | O que fazer |
| :--- | :--- | :--- |
| `--config is required for this subcommand` | O comando precisa do `config.yaml` do projeto | Passe `--config <arquivo>`; a [referência de comandos](commands.md) diz quais comandos o exigem |
| `riscv-tools <comando>: <texto>` | Um erro esperado, como um arquivo ou uma chave ausente | Leia o texto, que nomeia o que falta; o comando sai com status 1 |

## 4. A placa está ocupada

Cada placa tem um arquivo de trava, e quem a usa o mantém tomado durante a sessão. `riscv-tools board select` sai com 3 quando todas estão ocupadas, e `board lock --wait` espera a vez. [`board`](modules/board.md) descreve a trava e o `board doctor` confere as placas ligadas.

## 5. Testes pulados

A suíte pula os testes que precisam do GHDL, do GCC RISC-V, do Spike ou do `tclsh` quando a ferramenta não existe. Rode a suíte na imagem do [`Dockerfile`](development.md), que traz todas.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).
