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

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_project.py::test_the_manifest_is_written_and_read_back` | Os quatro campos sobrevivem à gravação |
| `tests/test_project.py::test_the_manifest_is_found_from_a_folder_inside` | A busca sobe de uma subpasta até o projeto |
| `tests/test_project.py::test_a_missing_or_incomplete_manifest_is_an_error` | Sem arquivo ou sem campo, o erro diz o que fazer |
| `tests/test_project.py::test_the_launcher_mounts_the_quartus_and_shares_the_network` | O script é executável, é shell válido e empresta o Quartus e a rede |
| `tests/test_project.py::test_the_launcher_drops_privileges` | O contêiner não recebe capacidades nem ganha privilégios |
| `tests/test_project.py::test_the_launcher_home_is_private_to_the_user` | O `HOME` do contêiner é uma pasta só do usuário |
| `tests/test_project.py::test_build_stops_after_the_chosen_quartus_step` | O comando é `program --stop-after` na configuração da plataforma |
| `tests/test_project.py::test_flash_holds_the_lock_of_the_board` | O programa roda dentro de `board lock --wait` na mesma placa, na configuração do Tests |
| `tests/test_project.py::test_flash_needs_the_tests_to_be_prepared` | Sem a configuração do Tests, o erro manda preparar o Tests |
| `tests/test_project.py::test_the_cable_is_found_by_the_idcode_of_the_board` | O cabo é achado pelo IDCODE da placa, mesmo com várias placas no computador |
| `tests/test_project.py::test_the_idcode_comes_from_the_board_catalog` | O IDCODE vem da cadeia JTAG do catálogo |
| `tests/test_project.py::test_the_launcher_takes_the_same_lock_as_the_host` | O `rt` compartilha o `/tmp` e o nome do computador, para pegar a mesma trava |
| `tests/test_project.py::test_the_files_of_the_platform_are_checked` | Arquivo ausente reprova com o conselho |
| `tests/test_project.py::test_the_quartus_tools_are_looked_up_on_the_path` | Ferramenta ausente reprova e indica o `./rt` |
| `tests/test_project.py::test_a_missing_cable_is_a_warning_not_a_failure` | A falta de cabo só avisa |
| `tests/test_project.py::test_the_header_constants_follow_the_platform` | Os valores do cabeçalho vêm do mapa |
| `tests/test_project.py::test_the_tests_help_names_the_project_and_the_program` | O help usa os nomes do projeto nos dois idiomas |
| `tests/test_project.py::test_the_project_command_runs_build_in_the_checkout` | O `build` roda no clone com a configuração certa |
| `tests/test_project.py::test_flash_without_an_image_exits_with_status_one` | O `flash` exige o `.mif` |
| `tests/test_project.py::test_the_project_command_needs_a_project` | Fora de um projeto, o erro indica o `new-project` |
| `tests/test_project.py::test_the_project_command_prints_the_tests_help` | O `help` imprime os valores da plataforma |
| `tests/test_platform_layout.py::test_the_help_reaches_the_tests_that_has_insper` | O trecho de git do `help` chega à versão com o submódulo, antes e depois de o `Tests` o trocar |
| `tests/test_project.py::test_flash_on_the_platform_base_needs_no_tests` | Na base `Platform`, o `flash` usa a configuração do projeto |
| `tests/test_project.py::test_a_project_without_a_board_cannot_flash` | Sem placa, o `flash` é recusado |
| `tests/test_project.py::test_the_base_help_follows_the_target` | Cada alvo tem os próprios passos, sem o `Tests` |
| `tests/test_project.py::test_the_project_command_prints_the_base_help` | Na base `Platform`, o `help` mostra como compilar |
| `tests/test_new_project.py::test_the_command_writes_the_manifest_and_the_launcher` | O `new-project` grava o `project.yaml` e o `rt` |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
