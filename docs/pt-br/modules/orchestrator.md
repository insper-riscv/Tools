# `orchestrator`

Compõe todos os outros módulos de hardware real numa rodada completa de testes. É a contraparte em hardware real do [`sim_runner`](sim_runner.md), que dirige o mesmo tipo de execução contra a simulação cocotb/GHDL em vez de uma placa física.

## 1. Rodando uma suíte

Antes do primeiro teste o `run` compila o projeto com a imagem dele e programa a placa.

Para cada teste de um manifest: recarrega a imagem de instruções dele por JTAG (veja [`rom_writer`](rom_writer.md)), escreve o `fromhost` para reiniciar (veja [`htif`](htif.md)), espera o `tohost` e, nos testes do tipo `memory`, faz o dump da memória de dados e a valida (veja [`ram_dump`](ram_dump.md), [`mem_validator`](mem_validator.md)).

A CLI roda o manifest inteiro por padrão, menos os programas de `orchestrator.interactive`, que só rodam quando um `--only` é dado e os nomeia. `--only` seleciona testes pelo nome e
`--exclude` omite testes pelo nome; as duas opções podem ser repetidas e aceitam
nomes separados por vírgulas. As exclusões são aplicadas depois das seleções, e
um nome desconhecido ou uma seleção final vazia é erro. Assim, testes que
precisam de equipamento externo dedicado podem ser encaminhados a outro harness
sem um erro de digitação recolocá-los silenciosamente na suíte genérica.
Um valor de filtro explicitamente vazio também é rejeitado, para uma variável
vazia de CI não transformar `--only` numa execução completa no hardware.

| Opção | Efeito |
| :--- | :--- |
| `--skip-reconfigure` | Não compila nem programa antes da suíte. Só com a placa já programada com um bitstream compatível |
| `--skip-recompile` | Programa o `.sof` já gerado sem recompilar. Só se o VHDL não mudou |
| `--wait-for-hardware` | Diante de uma falha de hardware, espera a placa voltar em vez de parar |

Um teste cujo `tohost` nunca muda, ou cuja gravação o núcleo não atende (um núcleo preso não inicia o programador da NOR), passa pela recuperação. Três níveis de recuperação rodam em ordem, cada um só tentado se o anterior não resolveu:

1. **Nova tentativa de recarga por JTAG**: tenta a mesma recarga das instruções mais uma vez, caso a tentativa anterior tenha sido um problema isolado.
2. **Reprogramar a partir do `.sof` existente**: barato (~10s), seguro só se o fonte VHDL não mudou desde que esse `.sof` foi gerado (veja o `program_only` do [`quartus_program`](quartus_program.md)).
3. **Recompilação completa + reprogramação**: o caminho lento, só tentado se o nível 2 falhou especificamente porque o `.sof` ainda não existe, e não porque a placa simplesmente estava inacessível. Uma recompilação completa gera o mesmo bitstream que o nível 2 já tentou, então repeti-la quando o problema é a própria placa gasta minutos sem recuperar nada.

Depois da recompilação, a recuperação espera `quartus.program_wait_seconds` e consulta o `tohost` até o teste terminar ou o timeout dele vencer.

## 2. Quando nenhuma nova tentativa automática ajuda

Uma falha cujo próprio texto de erro combina com uma assinatura conhecida de hardware/cabo (por exemplo `"can't scan jtag chain"`, `"jtag chain broken"`, `"hardware is not found"`) pula os níveis restantes: nenhum deles conserta uma chain JTAG fisicamente caída, e passar por recompilações de ~4-5 minutos cada, nessa situação, já se observou não recuperar nada.

Isso vale também para as escritas no display. O resultado do teste é gravado antes de o display ser atualizado.

Por padrão a suíte para e o comando sai com status 2, deixando `<build_dir>/real/run_progress.json`; repetir o mesmo comando retoma do teste que falhou. Com `--wait-for-hardware` o comando consulta a chain JTAG a cada poucos segundos (ver [`jtag`](jtag.md)) e retoma sozinho quando ela volta, por exemplo depois de alguém desligar e ligar a placa. É para uma sessão interativa; no CI fica o padrão. Um teste reprovado numa suíte completa sai com status 1.

## 3. Configuração

| Chave | Significado |
| :--- | :--- |
| `quartus.program_wait_seconds` | Quanto esperar após uma reprogramação feita pela recuperação (níveis 2 e 3) antes de continuar o teste (padrão `15`). |
| `quartus.default_timeout_seconds` | Timeout padrão por teste se o teste não define o próprio cabeçalho `RV32_TIMEOUT_S` (padrão `15`; veja [`compiler`](compiler.md)). |
| `orchestrator.interactive` | Nomes dos programas que esperam um host conversar com eles, como um monitor. A suíte sem `--only` os deixa de fora. |
| `orchestrator.board_display` | `true` mostra no display o número do programa em execução e mantém o primeiro LED vermelho aceso após uma falha (ver [`display`](display.md)). |

## 4. Pré-requisitos

- O Quartus Prime Lite no `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), instalado como no `QUARTUS_INSTALL.md` do Infra, e uma placa com um USB-Blaster conectado por JTAG.

## 5. Testes

O `tests/test_recovery.py` confere que um núcleo travado é reprogramado e o teste roda de novo, o `tests/test_runner_display.py` confere que o display mostra o número de cada programa (e nada quando está desligado), e o `tests/test_flash_loader.py` confere o `run_test_via_jtag`: com o carregador o núcleo reinicia sozinho e o host não dá o pulso do `fromhost`, que só vem depois da escrita pelo editor. A suíte inteira roda na placa: um runner self-hosted preparado como no `RUNNER_SETUP.md` do Infra roda a suíte de um projeto consumidor (`riscv-tools run`).

## 6. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml run
uv run riscv-tools --config /path/to/project/config.yaml run --wait-for-hardware
uv run riscv-tools --config /path/to/project/config.yaml run --skip-recompile
uv run riscv-tools --config /path/to/project/config.yaml run --only test-a,test-b
uv run riscv-tools --config /path/to/project/config.yaml run --exclude uart-echo,uart-tx
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).
