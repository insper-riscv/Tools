-- ============================================================================
-- DUT do teste de biblioteca e de arquivos de execução do simulador
-- ============================================================================
-- Lê um inteiro de "data.txt" no diretório de trabalho do simulador (como um
-- init_file do altsyncram é lido) e o publica em o_tohost somado de um por
-- helper_pkg.bump, uma função da biblioteca "helper", analisada à parte.
-- ============================================================================
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;

library helper;
use helper.helper_pkg.all;

entity dut is
    port (
        -- Valor lido de data.txt somado de um
        o_tohost : out integer
    );
end entity dut;

architecture rtl of dut is
    -- Lê o inteiro da primeira linha de data.txt
    impure function read_value return integer is
        -- Arquivo de dados do diretório de trabalho
        file data_file : text open read_mode is "data.txt";
        -- Primeira linha do arquivo
        variable row   : line;
        -- Inteiro extraído da linha
        variable value : integer;
    begin
        readline(data_file, row);
        read(row, value);
        return value;
    end function read_value;

    -- Valor de partida, lido na elaboração
    constant BASE_VALUE : integer := read_value;
begin
    o_tohost <= to_integer(unsigned(bump(std_logic_vector(to_unsigned(BASE_VALUE, 8)))));
end architecture rtl;
