# `project`

Comandos curtos para trabalhar num projeto criado por `new-project`, sem digitar as opções do `riscv-tools` nem as do Quartus. O projeto lembra a própria placa e a própria plataforma num arquivo `project.yaml`, e um script `rt` na pasta do projeto roda o `riscv-tools` na imagem `dev_tools` com o Quartus do computador.

## 1. O script `rt`

O `new-project` escreve o `rt` na pasta do projeto. Ele monta a pasta do projeto, o Quartus do computador (somente leitura) e a rede do computador no contêiner, e roda o `riscv-tools` lá dentro. Antes disso ele chama o `jtagconfig` do computador, que inicia o `jtagd` que o contêiner alcança pela rede; sem esse servidor o contêiner não enxerga o cabo USB-Blaster.

| Variável | Efeito |
| :--- | :--- |
| `QUARTUS_ROOT` | Pasta que guarda as versões do Quartus (padrão `/opt/altera_lite`) |
| `QUARTUS_VERSION` | Versão dentro dessa pasta (padrão `25.1std`) |
| `RISCV_TOOLS_HOST` | Nome do computador na trava da placa (padrão `hostname -s`) |
| `RISCV_TOOLS_IMAGE` | Imagem a usar (padrão `ghcr.io/insper-riscv/dev_tools:latest`) |

Qualquer subcomando passa pelo script, por exemplo `./rt project build` ou `./rt profiles --spec ...`. Num daemon do Docker com remapeamento de usuários, o `--network host` só é aceito junto do `--userns=host`, que o script passa. Com ele o contêiner sai do remapeamento e roda com o usuário do computador, sem capacidades.

O contêiner roda com o usuário que chamou o script, sem capacidades do Linux e sem poder ganhar privilégios. O `HOME` dele é a pasta `riscv-tools/home` dentro de `XDG_CACHE_HOME` (padrão `~/.cache`), que só o usuário acessa. Um `rt` já escrito não se atualiza sozinho; para receber essas opções, gere o projeto de novo ou copie o arquivo de um projeto novo.

O `rt` monta o `/tmp` inteiro do computador no contêiner, com leitura e escrita, porque as travas das placas ficam ali e só excluem quem abre o mesmo arquivo. O que roda no contêiner alcança, portanto, os arquivos que o usuário alcança no `/tmp`.

## 2. Uso

```bash
./rt project doctor
./rt project build
./rt project flash hardware/build/real/meu-programa.mif
./rt project help
```

| Ação | O que faz |
| :--- | :--- |
| `doctor` | Confere os arquivos da plataforma, as ferramentas do Quartus no `PATH` e o cabo JTAG; termina com status 1 se faltar um arquivo ou uma ferramenta, e só avisa se não houver cabo |
| `build` | Compila o projeto do Quartus até o passo de `--stop-after` (`map`, `fit` ou `sta`, padrão `sta`), sem gravar a placa; um projeto sem placa é recusado |
| `flash ARQUIVO.mif` | Reserva a placa, compila, grava o bitstream e embute o programa, na configuração do próprio projeto; um projeto com o clone do `Insper-RISC-V` usa a do `Tests` (`Tests/tools/riscv_build/config.<nome>.yaml`). Espera na fila se outra pessoa estiver com a placa; um projeto sem placa (simulação ou ASIC) é recusado |
| `help` | Imprime como compilar e rodar um programa seu, conforme o alvo do projeto; `--lang pt\|en` escolhe o idioma (padrão `pt`) |

A ação `migrate`, que cria o projeto de outra placa, está em [migrate.md](migrate.md).

O comando procura o `project.yaml` na pasta de `--dir` (padrão `.`) e nas pastas acima dela. Não precisa de `--config`.

## 3. O `project.yaml`

| Campo | Conteúdo |
| :--- | :--- |
| `name` | Nome do projeto, como foi digitado |
| `slug` | Identificador derivado do nome; nomeia a pasta, a plataforma e os arquivos |
| `board` | Placa do catálogo |
| `repo` | Pasta do espaço de trabalho (`hardware`), a partir do projeto; um projeto sobre o `Insper-RISC-V` guarda o clone dele |
| `platform` | Pasta da plataforma, a partir do espaço de trabalho |

## 4. O `help`

Num projeto sobre a base `Platform`, a ação `help` explica como criar um programa em C em `tests/c`, compilá-lo e rodá-lo: na placa (Spike, `build`, `flash`, `run` e `console`), na simulação (`sim` e `spike-run`) ou no ASIC (`sim` e `asic check`).

Num projeto com o clone do `Insper-RISC-V`, ela explica como baixar o repositório `Tests` na última versão que tem o submódulo `Insper-RISC-V`, apontá-lo para a plataforma do projeto, gerar a configuração derivada e o cabeçalho do mapa e compilar e rodar os testes. Os endereços do cabeçalho do mapa saem do `platform.yaml` do projeto: o fim da memória de dados, as palavras do hospedeiro e as duas bancas da memória de instruções.

## 5. Testes

| Comportamento verificado |
| :--- |
| Os quatro campos sobrevivem à gravação |
| A busca sobe de uma subpasta até o projeto |
| Sem arquivo ou sem campo, o erro diz o que fazer |
| O script é executável, é shell válido e empresta o Quartus e a rede |
| O contêiner não recebe capacidades nem ganha privilégios |
| O `HOME` do contêiner é uma pasta só do usuário |
| O comando é `program --stop-after` na configuração da plataforma |
| O programa roda dentro de `board lock --wait` na mesma placa, na configuração do Tests |
| Sem a configuração do Tests, o erro manda preparar o Tests |
| O cabo é achado pelo IDCODE da placa, mesmo com várias placas no computador |
| O IDCODE vem da cadeia JTAG do catálogo |
| O `rt` compartilha o `/tmp` e o nome do computador, para pegar a mesma trava |
| Arquivo ausente reprova com o conselho |
| Ferramenta ausente reprova e indica o `./rt` |
| A falta de cabo só avisa |
| Os valores do cabeçalho vêm do mapa |
| O help usa os nomes do projeto nos dois idiomas |
| O `build` roda no clone com a configuração certa |
| O `flash` exige o `.mif` |
| Fora de um projeto, o erro indica o `new-project` |
| O `help` imprime os valores da plataforma |
| O trecho de git do `help` chega à versão com o submódulo, antes e depois de o `Tests` o trocar |
| Na base `Platform`, o `flash` usa a configuração do projeto |
| Sem placa, o `flash` é recusado |
| Cada alvo tem os próprios passos, sem o `Tests` |
| Na base `Platform`, o `help` mostra como compilar |
| O `new-project` grava o `project.yaml` e o `rt` |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
