# Registro de Mudanças

Todas as mudanças relevantes de cada versão do `riscv-tools`. O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e as versões seguem o [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## 1. Não lançado

Mudanças já integradas à `main` que ainda não têm versão publicada entram aqui, no pull request que as faz.

## 2. 2.12.8 (2026-12-21)

### 2.1. Adicionado

- `SECURITY.md`, `CODEOWNERS`, `CHANGELOG.md` e a página de publicação de versão.
- `version` e `date-released` no `CITATION.cff`.

## 3. 2.12.2 (2026-12-20)

### 3.1. Corrigido

- O `check_config` recusa a pilha de retorno do trace sem modo e a janela de tag fora da faixa.

## 4. 2.12.1 (2026-12-20)

### 4.1. Corrigido

- Achados da auditoria da 2.12.0 e das suspeitas de bug do #288.
- O tamanho do setor aparece no erro da memória de instruções do `new-project`.

### 4.2. Alterado

- Docstrings e comentários do pacote e dos testes em português, com linhas de até 72 colunas.
- Documentação corrigida onde descrevia o código de forma errada (compilação, simulação, placa, verificação, plataforma e geradores).

## 5. 2.12.0 (2026-12-20)

As mudanças desta versão estão nas [notas do release](https://github.com/insper-riscv/Tools/releases/tag/v2.12.0). As versões anteriores têm as notas em [Releases](https://github.com/insper-riscv/Tools/releases).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](LICENSE).
