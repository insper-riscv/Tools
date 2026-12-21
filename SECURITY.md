# Política de Segurança

## 1. Versões Suportadas

| Versão | Recebe correção de segurança |
| :--- | :--- |
| A última publicada em [Releases](https://github.com/insper-riscv/Tools/releases) | Sim |
| As anteriores | Não |

## 2. Como Reportar uma Vulnerabilidade

1. Abra a aba **Security** do repositório e escolha **Report a vulnerability** (relato privado de vulnerabilidade do GitHub).
2. Descreva o que acontece, a versão do `riscv-tools`, os passos para reproduzir e o efeito esperado de um ataque.
3. Não abra uma issue pública nem um pull request com os detalhes antes da correção.

A equipe confirma o recebimento, avalia o relato e publica a correção numa nova versão, com o relato como aviso de segurança.

## 3. O que Está no Escopo

| Entrada | Tratamento |
| :--- | :--- |
| `config.yaml` do projeto | Entrada confiável: ele escolhe quais programas o `riscv-tools` inicia |
| Catálogo de placas e YAML de família | Entrada validada: o texto que chega a um arquivo Tcl ou SDC passa pelo validador de valores do Quartus |
| Variáveis de ambiente dos subprocessos | Os segredos conhecidos não são repassados aos programas filhos |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](LICENSE).
