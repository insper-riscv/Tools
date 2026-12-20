# `ntrace`

Decodifica o trace Nexus do RISC-V (N-Trace 1.0). Configurar, coletar, ler o ELF e levar cada endereço até a linha do código são do [trace_common](trace_common.md); o `riscv-tools trace decode` usa este módulo quando `DBG_TRACE_FORMAT` é `NTRACE`.

## 1. Mensagens e termos

Cada byte do trace leva 6 bits de mensagem (`MDO`) e 2 bits que marcam o fim de um campo ou da mensagem (`MSEO`). Cada mensagem é identificada pelo `TCODE`.

| Termo | Significado |
| :--- | :--- |
| `I-CNT` | Meias-palavras executadas desde a mensagem anterior |
| `HIST` | Um bit por desvio condicional, 1 para tomado |
| `SRC` | Número do hart que gerou a mensagem |
| `BTM` | Modo com uma mensagem por desvio tomado |
| `HTM` | Modo com os desvios no histórico |

| `TCODE` | Mensagem | Efeito na decodificação |
| :--- | :--- | :--- |
| 2 | `Ownership` | Informa o privilégio e o contexto |
| 3 e 11 | `DirectBranch` e a versão com sincronização | Segue o desvio tomado |
| 4 e 12 | `IndirectBranch` e a versão com sincronização | Vai ao endereço informado, por salto ou trap |
| 8 | `Error` | Marca o trecho perdido e espera a próxima sincronização |
| 9 | `ProgTraceSync` | Dá o endereço completo |
| 27 | `ResourceFull` | Soma o `I-CNT` cheio ou gasta o histórico cheio, com ou sem repetição |
| 28 e 29 | `IndirectBranchHist` e a versão com sincronização | Aplica o histórico e vai ao endereço informado |
| 30 | `RepeatBranch` | Repete a mensagem de desvio anterior |
| 33 | `ProgTraceCorrelation` | Percorre o trecho final e encerra |

O campo `SRC` e o carimbo de tempo são aceitos em todas as mensagens. O endereço é o completo na sincronização e a diferença por `XOR` nas demais. As mensagens reservadas e as do fabricante não mudam o caminho.

## 2. Otimizações

O decodificador tem de saber o que o codificador deixou de enviar.

| Otimização | Como é informada |
| :--- | :--- |
| Retorno implícito, com contador ou pilha de $2^n$ níveis, até 32 | `DBG_TRACE_RETURN_MODE` e `DBG_TRACE_RETURN_STACK` ($n$) da plataforma |
| Salto inferível em sequência | `--option sequential-jump=true` |
| Todos os saltos | `--option all-jumps=true` |
| Bits altos do endereço | `--option extend-address=true` |
| Histórico repetido e `RepeatBranch` | Sem opção, vêm nas mensagens |

As opções têm o mesmo nome no `trace configure`, que as liga no hardware.

No salto inferível em sequência, o destino é o registrador carregado pela instrução anterior, truncado na largura dos endereços do programa. O `cm.popret` não conta, porque o `ra` dele vem da pilha.

## 3. Opções do decodificador

| Opção | Valores | Efeito |
| :--- | :--- | :--- |
| `src-bits` | 0 a 12, padrão 0 | Largura do campo `SRC` |
| `source` | número, padrão 0 | Hart a decodificar |
| `jvt` | endereço | Base da tabela de saltos do `Zcmt`; sem a opção vale o símbolo `__jvt_base$` do ELF |
| `wrapped` | `true` ou `false` | Descarta o resto de mensagem no começo, quando a RAM deu a volta |

```bash
uv run riscv-tools trace decode --platform platform.yaml --elf programa.elf --input trace.bin \
    --option sequential-jump=true --option src-bits=2 --option source=1
```

Um trace que não combina com o programa interrompe a decodificação e informa a mensagem e o byte em que isso aconteceu.

## 4. Testes

| Teste | O que confere |
| :--- | :--- |
| `tests/test_ntrace_messages.py` | O transporte, cada mensagem de ida e volta e os bytes do exemplo da especificação. |
| `tests/test_ntrace_flow.py` | Os exemplos de `I-CNT`, `HIST` e endereço da especificação, cada otimização e os erros. |
| `tests/test_ntrace_protocol.py` | As opções e três traces do codificador em C de referência, comparados endereço a endereço. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
