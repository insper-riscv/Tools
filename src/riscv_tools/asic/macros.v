// Interface das macros do alvo ASIC para o Yosys: caixas-pretas parametrizadas, sem conteúdo.
//
// O plugin do GHDL cria um módulo só para cada componente sem arquitetura, com as larguras da
// primeira instância, e o hierarchy do Yosys corta as portas das demais para essas larguras. A
// síntese troca aquele módulo por estes, cujas larguras seguem os parâmetros de cada instância.
// As portas são as dos componentes que o Memory e o Peripherals declaram.

(* blackbox *)
module rom_1r #(
    parameter word_count = 1,
    parameter address_width = 1,
    parameter data_width = 1,
    parameter init_file = ""
) (
    input i_clk,
    input [address_width - 1:0] i_address,
    input i_rden,
    output [data_width - 1:0] o_q
);
endmodule

(* blackbox *)
module sram_1rw #(
    parameter word_count = 1,
    parameter address_width = 1,
    parameter data_width = 1,
    parameter byte_lanes = 1
) (
    input i_clk,
    input [address_width - 1:0] i_address,
    input [byte_lanes - 1:0] i_byteena,
    input [data_width - 1:0] i_data,
    input i_rden,
    input i_wren,
    output [data_width - 1:0] o_q
);
endmodule

(* blackbox *)
module sram_2rw #(
    parameter word_count = 1,
    parameter address_width = 1,
    parameter data_width = 1
) (
    input i_clk_a,
    input [address_width - 1:0] i_address_a,
    input [data_width - 1:0] i_data_a,
    input i_rden_a,
    input i_wren_a,
    output [data_width - 1:0] o_q_a,
    input i_clk_b,
    input [address_width - 1:0] i_address_b,
    input [data_width - 1:0] i_data_b,
    input i_rden_b,
    input i_wren_b,
    output [data_width - 1:0] o_q_b
);
endmodule

(* blackbox *)
module io_pad_bidir #(
    parameter width = 1
) (
    inout [width - 1:0] io_pad,
    input [width - 1:0] i_data,
    input [width - 1:0] i_enable,
    output [width - 1:0] o_data
);
endmodule
