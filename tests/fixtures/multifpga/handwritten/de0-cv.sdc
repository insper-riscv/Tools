# Relógios da plataforma SDRAM.
create_clock -name CLOCK_50 -period 20.000 [get_ports CLOCK_50]
derive_pll_clocks
derive_clock_uncertainty

# DRAM_CLK é a saída do PLL que vai ao chip, e o setup e o hold dele são conferidos contra ela. Os números
# do chip são os do datasheet ISSI IS42/45S16320D, grau -7 em latência CAS 3, com setup de entrada de 1,5 ns,
# hold de entrada de 0,8 ns e tempo de acesso após o relógio de 5,4 ns. O hold de saída é 2,5 ns, 0,2 ns mais
# conservador que os 2,7 ns do datasheet.
create_generated_clock -name DRAM_CLK_pin -source [get_pins {pll_inst|altera_pll_i|general[1].gpll~PLL_OUTPUT_COUNTER|divclk}] [get_ports DRAM_CLK]

set dram_out [get_ports {DRAM_ADDR[*] DRAM_BA[*] DRAM_CAS_N DRAM_RAS_N DRAM_WE_N DRAM_CS_N DRAM_CKE DRAM_LDQM DRAM_UDQM DRAM_DQ[*]}]
set_output_delay -clock DRAM_CLK_pin -max 1.5 $dram_out
set_output_delay -clock DRAM_CLK_pin -min -0.8 $dram_out
set_input_delay  -clock DRAM_CLK_pin -max 5.4 [get_ports {DRAM_DQ[*]}]
set_input_delay  -clock DRAM_CLK_pin -min 2.5 [get_ports {DRAM_DQ[*]}]

# O dado lido é lançado por uma borda de DRAM_CLK e capturado pelo relógio do controlador um ciclo depois da
# borda mais próxima. O chip responde um tempo tAC após a borda dele, maior que a folga entre os relógios.
set clk_mem {pll_inst|altera_pll_i|general[0].gpll~PLL_OUTPUT_COUNTER|divclk}
set_multicycle_path -setup -end -from [get_clocks DRAM_CLK_pin] -to [get_clocks $clk_mem] 2
set_multicycle_path -hold  -end -from [get_clocks DRAM_CLK_pin] -to [get_clocks $clk_mem] 1

# Os relógios do núcleo e o do controlador só se encontram na ponte, com sincronizadores de dois flip-flops para
# os toggles e o flag de init, e barramentos de pedido e de dado lido estáveis desde a borda em que um toggle
# vira até ser respondido. Nada entre os dois conjuntos é analisado como caminho síncrono, e cada cruzamento é
# limitado por um atraso menor que a latência dos sincronizadores (sem conferência de hold). O limite de 10 ns
# fica abaixo de dois períodos do relógio do controlador (2 x 10 ns = 20 ns a 100 MHz, a menor latência) e dos
# do núcleo a 100 MHz (2 x 10 ns = 20 ns), e vale de 50 a 100 MHz do núcleo sem mudança.
set clk_if    {pll_inst|altera_pll_i|general[2].gpll~PLL_OUTPUT_COUNTER|divclk}
set clk_core  {pll_inst|altera_pll_i|general[3].gpll~PLL_OUTPUT_COUNTER|divclk}
set mem_clocks  [get_clocks $clk_mem]
set core_clocks [get_clocks [list $clk_if $clk_core]]
set_max_delay -from $mem_clocks  -to $core_clocks 10
set_max_delay -from $core_clocks -to $mem_clocks  10
set_min_delay -from $mem_clocks  -to $core_clocks -10
set_min_delay -from $core_clocks -to $mem_clocks  -10

# O botão de reset, os LEDs e o display de sete segmentos são lentos e assíncronos ao relógio do núcleo. O
# registrador do display é escrito pelo núcleo e dirige os pinos HEX direto, sem exigência de tempo.
set_false_path -from [get_ports {FPGA_RESET_N}]
set_false_path -to   [get_ports {LEDR[*]}]
set_false_path -to   [get_ports {HEX0[*] HEX1[*] HEX2[*] HEX3[*] HEX4[*] HEX5[*]}]

# O relógio JTAG da porta de debug só encontra o do controlador no núcleo de debug, com sincronizadores de dois
# flip-flops para os toggles, e barramentos de comando e resultado estáveis desde antes de um toggle virar até ser
# respondido. Limitado por um atraso menor que a latência dos sincronizadores, sem hold (como nos do núcleo).
set tck_clocks [get_clocks altera_reserved_tck]
set_max_delay -from $mem_clocks -to $tck_clocks 10
set_max_delay -from $tck_clocks -to $mem_clocks 10
set_min_delay -from $mem_clocks -to $tck_clocks -10
set_min_delay -from $tck_clocks -to $mem_clocks -10

# A JTAG UART encontra o relógio JTAG do mesmo modo, no domínio do núcleo, com toggles por dois flip-flops, e
# o byte, o flag de push e a resposta estáveis desde antes de um toggle virar até ser respondido.
set_max_delay -from $core_clocks -to $tck_clocks 10
set_max_delay -from $tck_clocks -to $core_clocks 10
set_min_delay -from $core_clocks -to $tck_clocks -10
set_min_delay -from $tck_clocks -to $core_clocks -10
