# `log_setup`

🌐 [Português](log_setup.md) · [English](../../en/modules/log_setup.md)

Escolhe quantos registros de diagnóstico a linha de comando mostra.

## 1. Comportamento

1. O que um comando imprime como resultado continua na saída padrão e não passa pelo `logging`.
2. Os registros de diagnóstico, como o programa externo que vai rodar, o arquivo de configuração lido e o erro completo de um comando que falhou, vão pelo `logging` para a saída de erro, com o prefixo `riscv-tools:`.
3. O nível vem das opções globais.

| Opção | Nível | O que aparece |
| :--- | :--- | :--- |
| Nenhuma | `WARNING` | Avisos e erros |
| `-v` | `INFO` | Informações |
| `-vv` | `DEBUG` | Também os programas externos, os arquivos lidos e o traceback de um erro esperado |
| `-q` | `ERROR` | Só os erros |

## 2. Testes

`tests/test_log_setup.py` cobre o nível de cada combinação de opções e o nível do logger do pacote.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
