# `app_api`

A interface JSON que o PlatformApp usa. O app coleta escolhas e o Tools valida, deriva e escreve, de modo que o app não guarda nenhuma regra da plataforma.

## 1. Regras comuns

| Item | Regra |
| :--- | :--- |
| Saída | Um documento JSON em `stdout`; o que os passos imprimem vai para `stderr` |
| Código de saída | `0` com `ok` verdadeiro, `1` com `ok` falso, `2` com a linha de comando inválida |
| Envelope | `schema_version` 1, `command`, `tools_version`, `ok`, `data`, `problems` e, na falha, `error` com `code` e `message` |
| Achado | `severity` (`error`, `warning` ou `note`), `code`, `message` e `path` no documento da plataforma |
| `error.code` | `invalid_request`, `unsupported_schema`, `invalid_spec`, `invalid_platform`, `check_failed`, `generation_failed`, `git_failed`, `base_missing`, `exists`, `not_found`, `unknown_board` ou `stale_revision` |
| Endereços | Como no arquivo, em texto `0x`; campos `*_bytes` são números |

## 2. Comandos

| Comando | Efeito |
| :--- | :--- |
| `describe [--base DIR] [--board PLACA]` | Placas, alvos, limites (entre eles `onchip_first_with_bus`, a primeira memória de instruções dentro do núcleo com as demais no barramento), perfis, periféricos e tipos de campo da base local, ou do projeto de `--root`; `--board` acrescenta os pinos e as notas |
| `base status [--base DIR] [--no-remote]` | Commits da cópia local e se há versão nova |
| `base fetch [--base DIR] [--source URL]` | Baixa uma cópia local nova |
| `base update [--base DIR]` | Baixa ao lado e troca no fim, de modo que uma falha mantém a cópia anterior |
| `new-project --spec ARQUIVO` | Cria o projeto de um documento de escolhas ([new_project.md](new_project.md)) |
| `platform show --platform ARQUIVO` | O documento da plataforma, a revisão e o que ela resolve |
| `platform check --platform ARQUIVO` | Mapa, regras da placa e topo gerado em memória |
| `platform apply --platform ARQUIVO --changes ARQUIVO [--dry-run] [--generate]` | Muda a plataforma mantendo os comentários; os arquivos só são trocados depois de todos escritos |
| `project migrate --dir PASTA --board PLACA --to PASTA [--base DIR] [--dry-run]` | Cria o projeto de outra placa a partir de um e lista as pendências ([migrate.md](migrate.md)) |
| `asic generate\|check --platform ARQUIVO` | Os arquivos e a conferência da netlist de uma plataforma ASIC ([asic.md](asic.md)) |

A pasta da cópia local é `--base`, senão `RISCV_TOOLS_BASE`, senão `riscv-tools/base` na pasta de cache do usuário.

Em `describe`, `profiles.valid` é uma amostra de perfis válidos, até 512: cada base, cada extensão sozinha e combinações espalhadas, na ordem da matriz. A matriz tem mais de cem mil perfis com a manipulação de bits, e o `new-project` e o `platform check` aceitam qualquer nome válido, listado ou não.

`describe` também informa o que o bloco `core` aceita além das extensões.

| Campo de `profiles` | Conteúdo |
| :--- | :--- |
| `extra_implies` | O que cada extra liga junto, como o `C` com o `Zca` |
| `riscv_profiles` | Os perfis de `core.riscv_profile`, com a largura, a base, as extensões obrigatórias e os valores de parâmetro aceitos |
| `parameters` | Os parâmetros de `core.parameters`, com o tipo, os valores, o padrão e a marca dos que ainda não têm hardware |

Em `describe`, `limits.emulated_storage`, `limits.onchip_storage` e `limits.boot_storage` listam onde a base guarda uma memória `emulated`, uma `onchip` e a BOOT_MEMORY: `block`, e também `lut` quando o Memory dela traz a memória em lógica e a memória de instruções em lógica. O que cada placa aceita é conferido por `platform check` e `platform apply`.

O `describe` traz o que é preciso para escolher os pinos de um periférico ([memory_map.md](memory_map.md), seção 4.6.1).

| Campo | Conteúdo |
| :--- | :--- |
| `limits.peripheral_pins` | Verdadeiro quando a plataforma aceita `pins` |
| `peripheral_kinds[].pins` | Por valor que escolhe a entidade (vazio quando há uma só), cada pino com `name`, `direction`, `accepts` (as direções de sinal que servem), `required`, `width` (0 quando é variável) e `when`, o campo que o liga |
| `boards[].buses` e `boards[].console.uart` | Os sinais que a placa dá por padrão |
| `boards[].pins[]`, com `--board` | `direction`, `io_standard`, `conflict`, `free` (conector de expansão), `header`, `header_index` (o número que os blocos GPIO usam) e `component`, o componente da placa que ocupa o sinal |

### 2.1. O documento de `new-project --spec`

Um campo desconhecido é recusado, e `null` vale como ausente.

| Campo | Valor |
| :--- | :--- |
| `schema_version`, `name`, `target` | Obrigatórios; `target` é `fpga`, `simulation` ou `asic` |
| `board` | Placa do catálogo |
| `software`, `generate` | Booleanos, padrão `true` |
| `console` | `jtag` ou `pins` |
| `profile` | Perfil do núcleo |
| `instr`, `data` | Número de bytes ou texto como `"64K"` |
| `icache_bits`, `dcache_bits` | Inteiros; `0` desliga a cache |
| `peripherals` | Lista de nomes, sem repetição |

## 3. `platform apply`

O pedido tem `schema_version`, `changes`, e opcionalmente `revision`, `derive` e `resolve` (os `id` das pendências de uma migração que o pedido dá por resolvidas). A resposta traz em `pending` as que continuam abertas, `platform show` as devolve em `migration` e `platform check` as repete em `problems` com o código `migration` ([migrate.md](migrate.md)). O `describe` lista em `features` o que há além do contrato inicial (`project.migrate`).

| Operação | Efeito |
| :--- | :--- |
| `set` | Escreve `value` no caminho, criando os mapas que faltam |
| `delete` | Apaga o que está no caminho |
| `rename` | Troca a chave por `to` sem mudar a posição |

O valor `auto` numa `base` pede que o Tools escolha o endereço. Vale num bloco inteiro e também só no campo `base`, e o arquivo guarda o endereço escolhido.

| Onde está o `auto` | Endereço gravado |
| :--- | :--- |
| Memória de `memory.instructions` ou de `memory.data` | O que a memória teria sem `base` |
| `CLINT` e `PLIC` | `0xE0000000` e `0xF0000000`, se estiverem livres |
| Demais periféricos | A primeira janela livre e alinhada do tamanho do bloco, a partir da primeira janela depois de `0x80000000` |

Com `derive`, o que decorre das mudanças é atualizado, salvo o que o próprio pedido escreveu.

| Mudança | Atualiza |
| :--- | :--- |
| Base ou tamanho da memória de dados | As palavras `reserved` |
| Base ou tamanho da memória de instruções | `boot.entry` e as bancas, quando a plataforma as tem |
| Bancas ligadas ou desligadas | O que a seção 3.1 lista |
| Tipo da memória de dados | O relógio `mem` (que fica enquanto uma memória usa um chip) e a base do `config.yaml` |
| CLINT, PLIC, UART, CSRs ou console | As extensões de interrupção e a seção `interrupts` |
| Vídeo entra ou sai | `io.video` |
| Console | O `stdio.c` do `config.yaml` |
| Topo da placa | Os `requires` do componente em `paths.yaml` |

O resultado é conferido antes de gravar. Com erro nada é gravado, e os achados vão na resposta. Os arquivos do projeto (`paths.yaml`, `config.yaml` e `runtime/boot_memory.S`) só são mexidos nas plataformas criadas pelo `new-project`. Uma plataforma de placa sem o periférico `UART` é um erro, porque o topo não elabora sem a UART do console.

### 3.1. Bancas A e B da memória de instruções

Uma plataforma tem bancas enquanto `instr_banks.banks` as lista, e o `new-project` de uma placa as cria. Essa seção é a única mudança que o pedido precisa fazer.

| Pedido | Operação |
| :--- | :--- |
| Desligar | `{"op": "delete", "path": ["instr_banks", "banks"]}`, ou o mesmo em `["instr_banks"]` |
| Ligar | `{"op": "set", "path": ["instr_banks", "banks"], "value": "auto"}` |

O valor `auto` vira as bancas A e B, lado a lado e em múltiplos do setor (seção 3.2), da memória de instruções como ela fica depois de todas as mudanças. Ele vale mesmo sem `derive`, e uma plataforma sem placa o recusa. Com `derive`, a troca atualiza o resto.

| Item | Sem bancas | Com bancas |
| :--- | :--- | :--- |
| `instr_banks` | Sai, se só nomeia a região | `region` e `banks` |
| `boot.entry` | Base da memória de instruções, para onde o boot salta | Base da memória de instruções |
| `generate.bank_specs` e `generate.banks_h` | Saem | Um specs por banca e o cabeçalho, ao lado do `generate.specs` |
| `config.yaml` | Sem `flash_image`, com o specs que usa a memória de instruções inteira | `flash_image` na banca A, com o specs dela |
| `runtime/boot_memory.S` | Não inclui o cabeçalho das bancas | Inclui o cabeçalho das bancas |

Os arquivos de bancas já gerados ficam no disco quando as bancas saem. Nada os inclui nem os confere, e a geração seguinte com bancas os reescreve.

### 3.2. Setor das bancas

A base e o tamanho de cada banca são múltiplos do setor da primeira memória de instruções. Só uma memória que se apaga antes de gravar precisa de setores de 4 KiB.

| Primeira memória de instruções | Setor |
| :--- | :--- |
| Com `sector_bytes` escrito | O valor escrito |
| `flash`, ou plataforma sem `type` | 4 KiB |
| `onchip`, `sdram`, `sram` ou `emulated` | 1 KiB |

Trocar o tipo por um de setor maior recalcula as bancas, mesmo sem mudar a base ou o tamanho.

## 4. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_app_api.py` | Edição com comentários, derivações, gravação, revisão, cópia local, documentos de `describe` e as recusas |
| `tests/test_bank_choice.py` | Bancas desligadas e religadas num projeto criado, com o mapa gerado e conferido, o tamanho da memória de instruções mudando e os arquivos que sobram |

## 5. Suporte de memória no `describe`

### 5.1. Campos que dizem o que a base aceita

| Campo | Conteúdo |
| :--- | :--- |
| `features` | O que há além do contrato inicial; `project.migrate` é o comando `project migrate` ([migrate.md](migrate.md)) |
| `limits.bank_step_bytes` | O setor das bancas numa memória que não se apaga (seção 3.2) |
| `limits.peripheral_pins` | Verdadeiro quando um periférico externo aceita `pins` ([memory_map.md](memory_map.md), seção 4.6.1) |
| `limits.emulated_storage` | `["block"]`, ou `["block", "lut"]` quando o Memory da base traz a memória em lógica |
| `limits.onchip_storage` | O mesmo para a memória `onchip`, de instruções ou de dados, dentro do núcleo |
| `limits.boot_storage` | O mesmo para a BOOT_MEMORY (`memory.boot.storage`) |
| `limits.onchip_first_with_bus` | Verdadeiro quando a primeira memória de instruções pode ser `onchip` com as seguintes no barramento |
| `limits.data_free_base` | Verdadeiro: cada memória de `memory.data` aceita `base` (omitida, segue a anterior) e pode ficar em qualquer ordem, desde que acima das instruções e sem sobreposição |
| `limits.data_holes` | Verdadeiro: o que fica entre duas memórias de dados é um buraco que lê zero e descarta a escrita ([memory_choice.md](memory_choice.md), seção 2.8.1) |
| `boards[].memory_support` | Os tipos de memória de cada lado numa placa (seção 5.2) |

Em `platform show`, `resolved` traz o mapa já calculado de cada memória, para o app não somar tamanhos.

| Campo de `resolved` | Conteúdo |
| :--- | :--- |
| `memories[]` | Uma por segmento de `instructions` e de `data`, com `side`, `index` (a posição na lista), `type`, `base` e `end` (texto `0x...`), `size_bytes` e `on_bus` |
| `holes.instructions[]`, `holes.data[]` | Os buracos entre as memórias de cada lado, por endereço, com `base` e `size_bytes` |
| `data_roles.host_words_and_stack` | A posição em `memory.data` da memória de maior endereço, que guarda `tohost`, `fromhost`, `stdout` e a pilha |
| `data_roles.cache`, `data_roles.fetch` | A posição da memória que declara a cache de dados (a primeira que não é `onchip`) e a do `fetch` (`null` desligado) |

Com `derive`, a mudança da base ou do tamanho de uma memória de dados move as palavras `reserved` para o fim da memória de maior endereço.

### 5.2. `memory_support`

Cada placa traz `memory_support`, com `instructions`, `data`, `boot`, `logic` e `shared_chips` (os chips que os dois lados dividem, cada um com o seu `offset`). Cada lado tem `max_memories` (nulo é sem limite fixo) e a lista `types`.

| Campo de um tipo | Significado |
| :--- | :--- |
| `type` | `emulated`, `onchip`, `flash`, `sdram` ou `sram` |
| `max` | Máximo desse tipo no lado; nulo é sem limite fixo |
| `alone` | Vale como a única memória do lado |
| `combined` | Vale entre várias memórias do lado |
| `position` | `first` quando, entre várias, só vale como a primeira; nulo nos demais |
| `cache` | O segmento aceita `cache`; falso no `onchip`, que não tem cache própria |
| `needs_cache` | Nulo: nenhum tipo exige cache |
| `loader` | Nas instruções: `any` (gravado em qualquer posição), `first` (só como primeira) ou nulo |
| `host_access` | Nos dados: `always` |
| `storage` | Onde o FPGA pode guardar o tipo: `["block"]` nos chips da placa, e `["block", "lut"]` em `emulated` e `onchip` quando `limits.onchip_storage` traz `lut` |

Um segmento `emulated` ou `onchip` com `storage: lut` não é alcançado pela JTAG nos dados, e os segmentos `onchip` usam `on_bus: false`.

| Campo de `memory_support` | Significado |
| :--- | :--- |
| `boot.storage` | Onde a BOOT_MEMORY pode ficar, `["block"]` ou `["block", "lut"]` |
| `logic` | Nulo sem a memória em lógica na base; senão, o que a placa oferece para ela |
| `logic.mlab` | A família tem MLAB (Cyclone V): a memória com escrita usa blocos MLAB; sem ele usa registradores |
| `logic.logic_unit`, `logic.logic_total` | A unidade da lógica da placa (`alm` ou `le`) e o total |
| `logic.writable_bytes_estimate` | Estimativa dos bytes de memória com escrita que cabem em MLAB; o `fit` decide, e a conta de uma memória está em [fit_estimate](fit_estimate.md) |
| `logic.first_instructions_loader` | Verdadeiro com MLAB, e então o carregador da JTAG regrava a primeira memória de instruções em lógica; falso sem MLAB, e então são duas ROMs e o programa só muda gerando o bitstream de novo |
| `logic.rom_from_bitstream` | Verdadeiro: as demais memórias de instruções e a BOOT_MEMORY em lógica só recebem o conteúdo do bitstream |
| `logic.data_host_access` | Falso: a JTAG não alcança a memória de dados em lógica, então testes, `tohost`, carga, despejo e zerar pedem `block` |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
