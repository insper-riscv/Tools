# Guia de Contribuição

🌐 [Português](CONTRIBUTING.md) · [English](CONTRIBUTING.en.md)

Este documento define as regras obrigatórias de codificação, organização estrutural, documentação e verificação para qualquer contribuição ao repositório `Tools`.

## 1. Guias de Linguagem

As regras de codificação por linguagem ficam nos [guias de contribuição da organização](https://github.com/insper-riscv/.github/tree/main/contributing/pt-br), e valem aqui sem alteração. O repositório `Tools` usa as linguagens abaixo.

| Linguagem | Onde é usada | Guia |
| :--- | :--- | :--- |
| Python | Todo o pacote `riscv_tools` e os testes | [python.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/python.md) |
| VHDL | Os arquivos conferidos pelo módulo `vhdl_style` | [vhdl.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/vhdl.md) |
| C | Os programas e o runtime mínimo dos testes, em `tests/fixtures/` | [c.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/c.md) |
| Rust | O modelo `semihosting.rs` do `debug_session`, sem crate, conferido só pelo `rustfmt` | [rust.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/rust.md) |
| Dockerfile | O `Dockerfile` da raiz | [dockerfile.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/dockerfile.md) |
| Bash | Os scripts de shell das fixtures de `tests/fixtures` | [bash.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/bash.md) |
| Markdown | A documentação em `docs/`, os `README`, `CONTRIBUTING` e `AUTHORS` | [markdown.md](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/markdown.md) |

Os comandos que o CI roda para essas linguagens estão na seção 4, e a configuração do VSG deste repositório está na seção 5.

## 2. Organização em Módulos

Cada módulo do pacote (o [índice da documentação](docs/pt-br/README.md) lista todos) tem exatamente um trabalho. Ao adicionar ou
alterar código:

- Funcionalidade nova que não cabe na responsabilidade de um módulo existente
  ganha o **seu próprio módulo novo**; não a encaixe no módulo não relacionado
  mais próximo só porque é conveniente importar dele.
- Lógica necessária a **dois ou mais** módulos vira um módulo próprio (ou um
  pequeno helper privado compartilhado por import explícito), em vez de ser
  copiada em cada chamador. Duplicação entre módulos é como uma correção
  aplicada a uma cópia deixa a outra quebrada em silêncio, sem nada nos
  pontos de chamada indicando que existe uma segunda cópia.
- Se houver dúvida entre uma responsabilidade nova e uma que cabe num módulo
  existente, prefira o módulo menor e mais específico: juntar dois módulos
  depois é fácil; desembaraçar um módulo que acumulou vários trabalhos
  distintos não é.
- Todo código, teste ou documentação que lê ou escreve `tohost` e `fromhost` segue o protocolo HTIF descrito em [docs/pt-br/htif-protocol.md](docs/pt-br/htif-protocol.md): o formato do comando, a codificação de aprovado e falha e o uso do `fromhost` como reinício. Mudar qualquer um desses pontos exige atualizar esse documento no mesmo pull request.

## 3. Regras de Documentação Markdown

As regras de todo arquivo `.md` estão no [guia de Markdown da organização](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/markdown.md) e valem aqui sem alteração. Todo `README`, `CONTRIBUTING` e `AUTHORS` mantém as versões `*.md` e `*.en.md`.

## 4. Verificação Obrigatória Antes de Abrir Pull Request

Qualquer alteração em código, configuração ou documentação deve passar sem erros pelos comandos abaixo antes do envio. Supressões (`# noqa`, `# type: ignore`, `# nosec`) são proibidas; corrija a causa raiz.

```bash
uv run riscv-tools --root . check-guides  # Guias da org em todas as linguagens do repositório
uv run pytest                        # Suíte de testes
uv run riscv-tools --root . check-tree --kind tools                                    # Árvore do repositório
```

A parte do `check-guides` que confere C, Rust, Bash, Dockerfile, VHDL e Markdown roda no job `Repository: Guides`, na imagem `ci-elf` do repositório Infra, que traz o `clang-format`, o `clang-tidy`, o `rustfmt` e a picolibc; a parte de Python roda no job `Python: Lint`, na imagem `ci-vhdl`. O `paths.yaml` passa ao `clang-tidy` o alvo RISC-V e o caminho dos cabeçalhos dessa toolchain.

O job `Repository: Tree`, de um workflow à parte, roda `riscv-tools check-tree --kind tools` e `riscv-tools check-names` (antes dele o job marca o checkout como seguro para o git, porque roda dentro do contêiner). Um PR que muda código ou configuração sobe a versão do `pyproject.toml` e do `uv.lock` acima da `main` (job `Repository: Version-Bump`); um que muda só documentação, arquivos de CI ou ponteiros de submódulo não precisa.

O CI roda em todo pull request e em todo push na `main`, e executa esses comandos em três jobs, `Repository: Guides` (o `check-guides` de Markdown, Bash, Dockerfile, VHDL, C e Rust, num só job na imagem `ci-elf` com um só checkout, depois do `uv sync --locked`), `Python: Lint` (o `check-guides` do próprio repositório, depois do `uv sync --locked`, e não o `riscv-tools` da imagem, para a verificação usar o código sob teste) e `Python: Unit-Test` (a suíte de testes, numa imagem que o Docker do runner constrói a partir do `Dockerfile`). O job `CI: Gate` roda sempre e reúne o resultado dos demais: falha se `CI: Reuse` falhar ou se um job foi pulado sem um reaproveitamento válido. O nome `CI: Gate` é o check que o ruleset Only-PR da branch padrão exige, então renomeá-lo exige atualizar o ruleset junto.

Ao adicionar, renomear ou remover qualquer arquivo versionado, atualize imediatamente:
- `docs/pt-br/` e `docs/en/`
- `README.md`, `README.en.md` e a documentação afetada

## 5. Regras do VSG

O estilo de VHDL dos repositórios é conferido pelo VSG, com a configuração e as regras locais deste repositório (módulo `vhdl_style`).

| Regra | Especificação |
| :--- | :--- |
| Configuração | `src/riscv_tools/vhdl_style/vsg.yaml` é a configuração única do projeto; toda regra desativada ou alterada tem a justificativa em comentário acima dela |
| Regras locais | Um arquivo por regra em `src/riscv_tools/vhdl_style/local_rules/`, com o identificador `<grupo>_900` e a mensagem em português que cita a seção do `CONTRIBUTING.md` violada |
| Prefixos | Uma regra do VSG que só aceita sufixo (`process_600`) não serve para prefixo: desative-a no `vsg.yaml` e use a regra nativa que aceita prefixo (`process_036`, rótulo de processo com `proc_`) ou, se não houver, escreva uma regra local |
| `component` | A `component_900` aceita `component` somente para os nomes de `src/riscv_tools/vhdl_style/vendor_primitives.yaml`: as macros do alvo ASIC (`rom_1r`, `sram_1rw`, `sram_2rw` e `io_pad_bidir`, sem arquitetura e aceitas em qualquer arquivo), `altsyncram` e `sld_virtual_jtag` (megafunções que o Quartus Lite só expõe pelo pacote `altera_mf_components`, aceitas só com `altera_mf` visível no arquivo) e `sdram_platform_pll` (IP gerado em Verilog, sem entidade VHDL visível, aceito em qualquer arquivo); os demais IP gerados (`pll_0002`) saem da conferência por `tree.vhdl_style.exclude` do `paths.yaml`; incluir um nome exige justificativa, `requires_library` quando couber, e fixture em `tests/test_vhdl_style.py` |
| Isolamento | Uma regra local importa só o `capstone_rule`, nunca o `riscv_tools`, porque o VSG pode rodar num ambiente à parte |
| Testes | Toda regra local e toda mudança do `vsg.yaml` acompanham fixtures que passam e que reprovam em `tests/test_vhdl_style.py` |
| Lista de arquivos | Mudar o que o `riscv-tools vhdl-files` lista atualiza `docs/pt-br/modules/vhdl_style.md` e `docs/en/modules/vhdl_style.md` no mesmo pull request |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](LICENSE).
