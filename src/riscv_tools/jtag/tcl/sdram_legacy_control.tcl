# Controla a porta de depuração da SDRAM no protocolo legado (memory-v0.6, anterior à palavra de
# capacidades): além de ler e escrever palavras, faz o info (testa o hold e o CRC na placa), o hold e
# o crc (ver docs/pt-br/ram/sdram_debug.md no Memory).
#
# Uso: quartus_stp -t sdram_legacy_control.tcl <hardware> <device> info
#      quartus_stp -t sdram_legacy_control.tcl <hardware> <device> hold  <0|1>
#      quartus_stp -t sdram_legacy_control.tcl <hardware> <device> crc   <word_address> <word_count>
#      quartus_stp -t sdram_legacy_control.tcl <hardware> <device> read  <word_address> <word_count>
#      quartus_stp -t sdram_legacy_control.tcl <hardware> <device> write <word_address> <value> [<byte_enable>]
#      quartus_stp -t sdram_legacy_control.tcl <hardware> <device> fill  <word_address> <word_count> <value>
#      quartus_stp -t sdram_legacy_control.tcl <hardware> <device> load  <word_address> <file>
#
# Um endereço de palavra conta palavras de 32 bits a partir da base da SDRAM. info imprime
# INFO=<palavra de capacidades em hex>; crc imprime CRC=<hex>; read imprime WORDS=<valores, em
# decimal, separados por espaços>; hold, write e fill imprimem OK. load escreve as palavras de um
# arquivo de texto (uma palavra hexadecimal por linha) a partir do endereço de palavra, numa só
# sessão, e imprime OK <count>.
package require ::quartus::jtag

if {[llength $argv] < 3} {
    puts stderr "Usage: quartus_stp -t sdram_dbg.tcl <hardware> <device> read|write|fill <args>"
    exit 1
}
lassign $argv HW DEV CMD
set ARGS [lrange $argv 3 end]

# a instância Virtual JTAG da porta de depuração: o sld_instance_index da plataforma, passado pelo
# riscv-tools em RV32_SDRAM_DEBUG_INSTANCE (0 sem a variável)
set INSTANCE 0
if {[info exists ::env(RV32_SDRAM_DEBUG_INSTANCE)]} {
    set INSTANCE $::env(RV32_SDRAM_DEBUG_INSTANCE)
}

# comandos do registrador DEBUG (campo op)
set OP_STATUS 0
set OP_READ 1
set OP_WRITE 2
set OP_FILL 3
set OP_COUNT 4
set OP_READ_NEXT 5

set BUSY 1
set ERROR 2
set INITIALIZED 4
# quanto um comando pode demorar antes de ser dado como perdido: uma leitura ou escrita é rápida; um
# fill da SDRAM inteira leva cerca de dois segundos na placa
set DEADLINE_MS 3000
set FILL_DEADLINE_MS 60000

proc fail {code message} {
    puts stderr $message
    catch { device_unlock }
    catch { close_device }
    exit $code
}

# um shift do registrador DEBUG: devolve {status word data} do comando anterior
proc shift {op word data be} {
    global INSTANCE
    # o bit 24 do endereço de palavra viaja no bit 3 do op (o controlador da SDRAM de 128 MB da DE2-115 o usa;
    # o de 64 MB o ignora)
    set op [expr {$op | ((($word >> 24) & 1) << 3)}]
    set v [expr {($op << 60) | ($be << 56) | (($word & 0xFFFFFF) << 32) | ($data & 0xFFFFFFFF)}]
    set r [device_virtual_dr_shift -instance_index $INSTANCE -length 64 \
               -dr_value [format %016llx $v] -value_in_hex]
    scan $r %llx x
    return [list [expr {($x >> 56) & 0xFF}] [expr {($x >> 32) & 0xFFFFFF}] [expr {$x & 0xFFFFFFFF}]]
}

# faz shifts até o comando anterior terminar (ou passar deadline_ms): devolve o {status word data} dele
proc settle {{deadline_ms 3000}} {
    global OP_STATUS BUSY ERROR
    set end [expr {[clock milliseconds] + $deadline_ms}]
    while {[clock milliseconds] < $end} {
        lassign [shift $OP_STATUS 0 0 0xF] status word data
        if {!($status & $BUSY)} {
            if {$status & $ERROR} { fail 4 "the SDRAM controller did not answer" }
            return [list $status $word $data]
        }
    }
    fail 5 "the debug command never finished"
}

if {[catch {
    set hw_name $HW
    open_device -hardware_name $HW -device_name $DEV
    device_lock -timeout 10000
    device_virtual_ir_shift -instance_index $INSTANCE -ir_value 1 -no_captured_ir_value
} err]} {
    fail 2 "cannot open the debug port: $err"
}

lassign [settle $DEADLINE_MS] status word data
if {!($status & $INITIALIZED)} { fail 6 "the SDRAM is not initialized" }

switch -- $CMD {
    info {
        # Este protocolo é anterior ao INFO. Testa de fato o hold e o CRC sem escritas.
        set prior [expr {($status >> 5) & 1}]
        shift 7 0 1 0
        lassign [settle] status word data
        if {!($status & 32)} { fail 7 "the debug port did not confirm CPU hold" }
        shift $OP_READ 0 0 15
        lassign [settle] status word value
        set bytes [binary format cccc [expr {$value & 255}] [expr {($value >> 8) & 255}] [expr {($value >> 16) & 255}] [expr {($value >> 24) & 255}]]
        set expected [expr {[zlib crc32 $bytes] & 0xFFFFFFFF}]
        shift 7 0 1 1
        lassign [settle 30000] status word crc
        shift 7 0 $prior 0
        lassign [settle] status word data
        if {(($status >> 5) & 1) != $prior} { fail 7 "the debug port did not restore CPU hold" }
        if {$crc != $expected} { fail 7 "the debug port failed its CRC probe" }
        puts "INFO=00030000"
    }
    hold {
        lassign $ARGS value
        if {$value ne "0" && $value ne "1"} { fail 1 "hold expects 0 or 1" }
        shift 7 0 $value 0
        lassign [settle] status word data
        if {(($status >> 5) & 1) != $value} { fail 7 "the debug port did not confirm CPU hold" }
        puts "OK"
    }
    crc {
        lassign $ARGS first count
        shift 7 $first $count 1
        lassign [settle 30000] status word data
        puts [format "CRC=%08x" $data]
    }
    read {
        lassign $ARGS first count
        set words {}
        for {set i 0} {$i < $count} {incr i} {
            if {$i == 0} { shift $OP_READ $first 0 0xF } else { shift $OP_READ_NEXT 0 0 0xF }
            lassign [settle] status word data
            lappend words $data
        }
        puts "WORDS=$words"
    }
    write {
        lassign $ARGS first value be
        if {$be eq ""} { set be 0xF }
        shift $OP_WRITE $first $value $be
        settle
        puts "OK"
    }
    fill {
        lassign $ARGS first count value
        shift $OP_COUNT 0 $count 0xF
        settle
        shift $OP_FILL $first $value 0xF
        settle $FILL_DEADLINE_MS
        puts "OK"
    }
    load {
        lassign $ARGS first path
        if {[catch {open [file join [pwd] $path] r} fh]} { fail 1 "cannot open $path: $fh" }
        set count 0
        while {[gets $fh line] >= 0} {
            set line [string trim $line]
            if {$line eq ""} { continue }
            if {[scan $line %x value] != 1} { fail 1 "not a hexadecimal word: $line" }
            shift $OP_WRITE [expr {$first + $count}] $value 0xF
            settle
            incr count
        }
        close $fh
        puts "OK $count"
    }
    default { fail 1 "unknown command $CMD" }
}

device_unlock
close_device
exit 0
