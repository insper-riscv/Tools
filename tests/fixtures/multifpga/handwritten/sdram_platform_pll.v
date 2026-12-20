// PLL da plataforma SDRAM, com um VCO de 1000 MHz a partir do relógio de 50 MHz da placa. O mesmo PLL dá o
// relógio da SDRAM (1000 / 10 = 100 MHz) e os do núcleo (1000 / 13 = 76,923 MHz, a maior frequência que fechou o tempo nas cinco sementes; 1000 / 10 = 100 MHz).
// A frequência e a fase dos relógios da SDRAM são a seção `sdram` do platform.yaml (as conferências dele mantêm este
// arquivo igual). O controlador roda no relógio do núcleo a 100 MHz, e por isso os caminhos dos pinos têm 10 ns.
//
//   outclk_0  100,000 MHz, fase 0        o controlador da SDRAM
//   outclk_1  100,000 MHz, fase 4000 ps  o pino DRAM_CLK (medido pela análise de tempo do Quartus nas 5 sementes)
//   outclk_2   76,923 MHz, fase 0        memórias de instrução (clk_if)
//   outclk_3   76,923 MHz, fase 7500 ps  o núcleo e as memórias de dados (clk_idexmem), cerca de 208 graus depois
//                                         (a seção `pll` do platform.yaml; o passo de um VCO de 1000 MHz é 125 ps)
`timescale 1ns/10ps
module sdram_platform_pll (
	input  wire refclk,
	input  wire rst,
	output wire outclk_0,
	output wire outclk_1,
	output wire outclk_2,
	output wire outclk_3,
	output wire locked
);

	altera_pll #(
		.fractional_vco_multiplier("false"),
		.reference_clock_frequency("50.0 MHz"),
		.operation_mode("direct"),
		.number_of_clocks(4),
		.output_clock_frequency0("100.000000 MHz"),
		.phase_shift0("0 ps"),
		.duty_cycle0(50),
		.output_clock_frequency1("100.000000 MHz"),
		.phase_shift1("4000 ps"),
		.duty_cycle1(50),
		.output_clock_frequency2("76.923077 MHz"),
		.phase_shift2("0 ps"),
		.duty_cycle2(50),
		.output_clock_frequency3("76.923077 MHz"),
		.phase_shift3("7500 ps"),
		.duty_cycle3(50),
		.pll_type("General"),
		.pll_subtype("General")
	) altera_pll_i (
		.rst	(rst),
		.outclk	({outclk_3, outclk_2, outclk_1, outclk_0}),
		.locked	(locked),
		.fboutclk	( ),
		.fbclk	(1'b0),
		.refclk	(refclk)
	);

endmodule
