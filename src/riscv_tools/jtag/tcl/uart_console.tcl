# Lê o que o programa imprime pela UART JTAG (uma instância Virtual JTAG com um registrador de
# 48 bits, ver docs/EXTERNAL_BUS.md em Memory) e, opcionalmente, envia bytes a ela.
#
# Uso: quartus_stp -t uart_console.tcl <hardware> <device> <seconds> [<bytes hex a enviar>]
#      quartus_stp -t uart_console.tcl <hardware> <device> <seconds> -
#
# Faz scans um atrás do outro por <seconds> segundos (0 = até o processo ser morto). Sempre que
# chegam bytes, imprime uma linha BYTES=<dígitos hex> e descarrega o buffer, então quem lê vê a
# saída à medida que é produzida. Os bytes a enviar vão um por scan, logo no começo. Com "-" no
# lugar dos bytes, o script lê linhas de dígitos hex da entrada padrão enquanto faz os scans e
# envia os bytes delas, um por scan, até a entrada acabar e o programa ficar calado por um
# segundo e meio (uso interativo: quem lê digita, o programa responde).
package require ::quartus::jtag

if {[llength $argv] < 3} {
    puts stderr "Usage: quartus_stp -t uart_console.tcl <hardware> <device> <seconds> [<hex bytes>]"
    exit 1
}
lassign $argv HW DEV SECONDS
set SEND {}
set INTERACTIVE 0
if {[llength $argv] > 3 && [lindex $argv 3] eq "-"} {
    set INTERACTIVE 1
    fconfigure stdin -blocking 0
} elseif {[llength $argv] > 3} {
    set hex [lindex $argv 3]
    for {set i 0} {$i + 1 < [string length $hex]} {incr i 2} {
        lappend SEND [scan [string range $hex $i [expr {$i + 1}]] %x]
    }
}
# a UART é a segunda instância Virtual JTAG; a porta de depuração da SDRAM é a primeira
set INSTANCE 1

proc fail {code message} {
    puts stderr $message
    catch { device_unlock }
    catch { close_device }
    exit $code
}

if {[catch {
    open_device -hardware_name $HW -device_name $DEV
    device_lock -timeout 10000
    device_virtual_ir_shift -instance_index $INSTANCE -ir_value 1 -no_captured_ir_value
} err]} {
    fail 2 "cannot open the UART: $err"
}

proc read_typed {} {
    # os dígitos hex digitados desde o último scan, como lista de bytes; marca o fim no fim da entrada
    global SEND INPUT_DONE
    while {[gets stdin hex] >= 0} {
        for {set i 0} {$i + 1 < [string length $hex]} {incr i 2} {
            lappend SEND [scan [string range $hex $i [expr {$i + 1}]] %x]
        }
    }
    if {[eof stdin]} { set INPUT_DONE 1 }
}

set INPUT_DONE 0
set last [clock milliseconds]
set end [expr {$SECONDS > 0 ? [clock milliseconds] + int($SECONDS * 1000) : 0}]
while {1} {
    if {$INTERACTIVE} {
        read_typed
        if {$INPUT_DONE && [llength $SEND] == 0 && [clock milliseconds] - $last > 1500} { break }
        if {[llength $SEND] > 0} { set last [clock milliseconds] }
    }
    set v 0
    if {[llength $SEND] > 0} {
        set v [expr {0x100 | [lindex $SEND 0]}]
        set SEND [lrange $SEND 1 end]
    }
    set r [device_virtual_dr_shift -instance_index $INSTANCE -length 48 \
               -dr_value [format %012llx $v] -value_in_hex]
    scan $r %llx x
    set n [expr {($x >> 32) & 7}]
    if {$n > 0} {
        set out ""
        for {set i 0} {$i < $n} {incr i} {
            append out [format %02x [expr {($x >> (8 * $i)) & 0xFF}]]
        }
        puts "BYTES=$out"
        flush stdout
        set last [clock milliseconds]
    }
    if {$end != 0 && [clock milliseconds] >= $end && [llength $SEND] == 0} { break }
}
catch { device_unlock }
catch { close_device }
