# Grava e lê a única cópia da FLASH interna pelo seu carregador JTAG (uma instância Virtual JTAG
# com um registrador CMD de 64 bits e um registrador STREAM, ver docs/*/rom/flash_loader.md em
# Memory).
#
# Uso: quartus_stp -t flash_loader.tcl <hardware> <device> halt
#      quartus_stp -t flash_loader.tcl <hardware> <device> run
#      quartus_stp -t flash_loader.tcl <hardware> <device> summary
#      quartus_stp -t flash_loader.tcl <hardware> <device> read <word_address> <word_count>
#      quartus_stp -t flash_loader.tcl <hardware> <device> load <word_address> <file> <count> <sum> <run|hold>
#
# Um endereço de palavra conta palavras de 32 bits a partir do início do IP de FLASH. halt para o
# core, run o libera (ele reinicia pela memória de boot). summary imprime SUMMARY=<count> <sum>, as
# palavras gravadas desde o último halt e o checksum delas. read imprime WORDS=<valores, em decimal,
# separados por espaços>. load para o core, grava as palavras de um arquivo de texto (uma palavra
# hexadecimal por linha) a partir do endereço de palavra em poucos scans longos, cada um aberto por
# um start bit, compara a contagem e o checksum que o carregador informa com os esperados e libera o
# core quando o último argumento é run; imprime OK <count> <sum>.
package require ::quartus::jtag

if {[llength $argv] < 3} {
    puts stderr "Usage: quartus_stp -t flash_loader.tcl <hardware> <device> halt|run|summary|read|load <args>"
    exit 1
}
lassign $argv HW DEV CMD
set ARGS [lrange $argv 3 end]

# comandos do registrador CMD (campo op)
set OP_NOP 0
set OP_HALT 1
set OP_RUN 2
set OP_READ 4
set OP_SUMMARY 5
set OP_CURSOR 6
# instruções da instância Virtual JTAG
set IR_CMD 1
set IR_STREAM 2

set BUSY 1
set HALTED 2
set REFUSED 4
set OVERRUN 8
set DEADLINE_MS 3000
# palavras por scan do registrador STREAM
set CHUNK_WORDS 1024

proc fail {code message} {
    puts stderr $message
    catch { device_unlock }
    catch { close_device }
    exit $code
}

# um shift do registrador CMD: devolve {status word data} do comando anterior
proc shift {op word data} {
    set v [expr {($op << 60) | (($word & 0xFFFFFF) << 32) | ($data & 0xFFFFFFFF)}]
    set r [device_virtual_dr_shift -instance_index 0 -length 64 \
               -dr_value [format %016llx $v] -value_in_hex]
    scan $r %llx x
    return [list [expr {($x >> 56) & 0xFF}] [expr {($x >> 32) & 0xFFFFFF}] [expr {$x & 0xFFFFFFFF}]]
}

# faz shifts até o comando anterior terminar: devolve o {status word data} dele
proc settle {} {
    global OP_NOP BUSY DEADLINE_MS
    set end [expr {[clock milliseconds] + $DEADLINE_MS}]
    while {[clock milliseconds] < $end} {
        lassign [shift $OP_NOP 0 0] status word data
        if {!($status & $BUSY)} { return [list $status $word $data] }
    }
    fail 5 "the loader command never finished"
}

proc select_ir {value} {
    device_virtual_ir_shift -instance_index 0 -ir_value $value -no_captured_ir_value
}

if {[catch {
    open_device -hardware_name $HW -device_name $DEV
    device_lock -timeout 10000
    select_ir $IR_CMD
} err]} {
    fail 2 "cannot open the loader port: $err"
}

# para o core e espera o carregador confirmar
proc halt_core {} {
    global OP_HALT HALTED
    shift $OP_HALT 0 0
    lassign [settle] status word data
    if {!($status & $HALTED)} { fail 6 "the loader did not halt the core" }
}

proc summary {} {
    global OP_SUMMARY
    shift $OP_SUMMARY 0 0
    lassign [settle] status count sum
    return [list $count $sum]
}

switch -- $CMD {
    halt { halt_core; puts "OK" }
    run {
        shift $OP_RUN 0 0
        settle
        puts "OK"
    }
    summary {
        lassign [summary] count sum
        puts "SUMMARY=$count $sum"
    }
    read {
        lassign $ARGS first count
        halt_core
        set words {}
        for {set i 0} {$i < $count} {incr i} {
            shift $OP_READ [expr {$first + $i}] 0
            lassign [settle] status word data
            lappend words $data
        }
        puts "WORDS=$words"
    }
    load {
        lassign $ARGS first path expected_count expected_sum after
        if {[catch {open [file join [pwd] $path] r} fh]} { fail 1 "cannot open $path: $fh" }
        set words {}
        while {[gets $fh line] >= 0} {
            set line [string trim $line]
            if {$line eq ""} { continue }
            if {[scan $line %x value] != 1} { fail 1 "not a hexadecimal word: $line" }
            lappend words $value
        }
        close $fh
        halt_core
        shift $OP_CURSOR $first 0
        select_ir $IR_STREAM
        set total [llength $words]
        for {set at 0} {$at < $total} {incr at $CHUNK_WORDS} {
            set chunk [lrange $words $at [expr {$at + $CHUNK_WORDS - 1}]]
            # o scan começa com um start bit (1) e depois vêm as palavras, a primeira nos bits
            # menos significativos: o carregador não aceita palavra antes do start bit, então o
            # scan não depende de quantos clocks o hub Virtual JTAG põe entre suas flags de
            # estado e o dado
            set value 0
            foreach w [lreverse $chunk] { set value [expr {($value << 32) | $w}] }
            set value [expr {($value << 1) | 1}]
            set bits [expr {32 * [llength $chunk] + 1}]
            set hex [format %0[expr {($bits + 3) / 4}]llx $value]
            device_virtual_dr_shift -instance_index 0 -length $bits \
                -dr_value $hex -value_in_hex -no_captured_dr_value
        }
        select_ir $IR_CMD
        lassign [settle] status word data
        if {$status & $OVERRUN} { fail 7 "the loader dropped a word (status $status)" }
        if {$status & $REFUSED} { fail 7 "the loader refused a write (status $status)" }
        lassign [summary] count sum
        if {$count != $expected_count || $sum != $expected_sum} {
            fail 8 "the image arrived wrong: $count words, sum $sum; expected $expected_count words, sum $expected_sum"
        }
        if {$after eq "run"} {
            shift $OP_RUN 0 0
            settle
        }
        puts "OK $count $sum"
    }
    default { fail 1 "unknown command $CMD" }
}

device_unlock
close_device
exit 0
