"""Testes do papel de vídeo, com esquema, resolução e regras V20-V22."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from catalog_support import fresh_board, fresh_platform, write
from support import check, check_equal, check_in
from video_support import (
    ROLE,
    video_board,
    video_modes,
    video_platform,
    write_video_catalog,
)

from riscv_tools.board_check import check_catalog, check_platform
from riscv_tools.board_schema import (
    Catalog,
    PlatformVideo,
    SchemaError,
    VideoRole,
    parse_board,
    parse_platform_fields,
    parse_video_modes,
    read_platform_video,
)
from riscv_tools.board_video import (
    VideoError,
    VideoPlan,
    aspect_of,
    plan_video,
    resolve_mode,
)


def _modes() -> dict[str, Any]:
    """Lê os modos dos testes com o leitor real."""
    return parse_video_modes(video_modes())


def _plan(request: PlatformVideo, role: VideoRole = ROLE) -> VideoPlan:
    """Resolve um pedido sobre o papel dos testes."""
    return plan_video(role, _modes(), request)


def test_a_board_reads_its_video_role() -> None:
    """O papel guarda o tipo, os bits, o prefixo e os modos."""
    board = parse_board(video_board())
    check_equal(board.video, ROLE)
    check_in("leds", board.io)
    check("video" not in board.io)


def test_a_board_without_video_has_none() -> None:
    """O papel é opcional."""
    check_equal(parse_board(fresh_board()).video, None)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("kind", "dvi", "board.io.video.kind must be one of vga, hdmi"),
        ("channel_bits", 6, "board.io.video.channel_bits must be 4 or 8"),
        (
            "default_mode",
            "800x600@60",
            "board.io.video.default_mode 800x600@60 is not in modes",
        ),
        (
            "modes",
            ["VGA"],
            "board.io.video.modes 'VGA' is not <width>x<height>@<hertz>",
        ),
        ("colour", 1, "board.io.video.colour is not a field of the schema"),
    ],
)
def test_a_wrong_video_field_is_reported(
    field: str, value: Any, message: str
) -> None:
    """Cada erro do papel tem uma mensagem com o seu caminho."""
    raw = video_board(modes=("640x480@60",))
    raw["io"]["video"][field] = value
    with pytest.raises(SchemaError) as bad:
        parse_board(raw)
    check_in(message, bad.value.problems)


def test_the_catalog_of_modes_is_read() -> None:
    """Os totais, os porches e a polaridade têm tipo."""
    mode = _modes()["800x600@60"]
    check_equal((mode.width, mode.height, mode.refresh_hz), (800, 600, 60))
    check_equal(mode.pixel_clock_mhz, 40)
    check_equal(mode.horizontal.total, 1056)
    check_equal(mode.horizontal.positive, True)
    check_equal(_modes()["640x480@60"].vertical.positive, False)


def test_a_mode_total_must_add_up() -> None:
    """Um total que não é visível + porches + sync é recusado."""
    raw = video_modes()
    raw["modes"]["640x480@60"]["horizontal"]["total"] = 801
    with pytest.raises(SchemaError) as bad:
        parse_video_modes(raw)
    check_in(
        "video-modes.modes.640x480@60.horizontal.total is 801 but "
        "visible + front_porch + sync + back_porch is 800",
        bad.value.problems,
    )


def test_a_mode_name_must_match_its_visible_area() -> None:
    """O nome e a área visível não podem discordar."""
    raw = video_modes()
    raw["modes"]["640x480@60"]["vertical"] = raw["modes"]["800x600@60"][
        "vertical"
    ]
    with pytest.raises(SchemaError) as bad:
        parse_video_modes(raw)
    check_in(
        "video-modes.modes.640x480@60: the name says 640x480 but the "
        "visible area is 640x600",
        bad.value.problems,
    )


def test_an_unknown_mode_key_is_refused() -> None:
    """Uma chave de modo escrita errada não é ignorada."""
    raw = video_modes()
    raw["modes"]["640x480@60"]["clock"] = 25
    with pytest.raises(SchemaError):
        parse_video_modes(raw)


def _platform_video(text: str) -> PlatformVideo | None:
    """Lê o pedido de vídeo de uma plataforma escrita em YAML."""
    return read_platform_video(yaml.safe_load(text))


def test_a_platform_without_video_asks_for_none() -> None:
    """Nada é planejado quando a plataforma não menciona vídeo."""
    check_equal(read_platform_video(fresh_platform()), None)
    check_equal(parse_platform_fields(fresh_platform()).video, None)


def test_an_empty_video_request_takes_the_board_default() -> None:
    """`io.video: {}`, um valor nulo e o periférico pedem vídeo."""
    check_equal(_platform_video("io: {video: {}}"), PlatformVideo())
    check_equal(_platform_video("io: {video: null}"), PlatformVideo())
    peripheral = "peripherals: [{name: VIDEO, base: 0x10, size: 16}]"
    check_equal(_platform_video(peripheral), PlatformVideo())


def test_an_unquoted_aspect_is_understood() -> None:
    """O YAML lê 16:9 como número, e o leitor obtém a proporção."""
    wide = _platform_video("io: {video: {aspect: 16:9}}")
    check_equal(wide, PlatformVideo.of(aspect="16:9"))
    classic = _platform_video("io: {video: {aspect: '4:3'}}")
    check_equal(classic, PlatformVideo.of(aspect="4:3"))


def test_the_other_request_fields_are_read() -> None:
    """Cada campo do pedido chega ao registro."""
    request = _platform_video(
        "io: {video: {width: 1280, height: 720, refresh_hz: 60, "
        "channel_bits: 4, fb_width: 320, fb_height: 200, "
        "outside_manual: true}}"
    )
    check_equal(
        request,
        PlatformVideo.of(
            width=1280,
            height=720,
            refresh_hz=60,
            channel_bits=4,
            fb_width=320,
            fb_height=200,
            outside_manual=True,
        ),
    )


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{width: 640}", "platform.io.video.width and height must be"),
        ("{fb_width: 640}", "platform.io.video.fb_width and fb_height"),
        ("{aspect: '5:4'}", "platform.io.video.aspect must be one of"),
        ("{channel_bits: 6}", "platform.io.video.channel_bits must be"),
        ("{depth: 1}", "platform.io.video.depth is not a field"),
    ],
)
def test_a_wrong_request_is_reported(text: str, message: str) -> None:
    """Cada erro do pedido tem uma mensagem com o seu caminho."""
    with pytest.raises(SchemaError) as bad:
        _platform_video(f"io: {{video: {text}}}")
    check(any(message in problem for problem in bad.value.problems))


def test_the_video_role_does_not_become_a_count_and_need() -> None:
    """`io.video` não é lido como `{count, need}`."""
    fields = parse_platform_fields(video_platform(aspect="4:3"))
    check_equal(fields.video, PlatformVideo.of(aspect="4:3"))
    check("video" not in fields.io)


def test_the_default_mode_is_the_board_default() -> None:
    """Sem nenhum campo o modo é o `default_mode`."""
    plan = _plan(PlatformVideo())
    check_equal(plan.mode.name, "640x480@60")
    check_equal((plan.fb_width, plan.fb_height), (640, 480))
    check_equal(plan.channel_bits, 8)


def test_an_aspect_picks_the_largest_mode_of_the_board() -> None:
    """A placa lista 800x600 como 4:3 e 1280x720 como 16:9."""
    check_equal(_plan(PlatformVideo.of(aspect="4:3")).mode.name, "800x600@60")
    check_equal(
        _plan(PlatformVideo.of(aspect="16:9")).mode.name, "1280x720@60"
    )


def test_an_aspect_ignores_the_modes_the_board_does_not_list() -> None:
    """1024x768 é 4:3 no catálogo, mas não está nos modos da placa."""
    role = VideoRole("vga", 8, "VGA", "640x480@60", ("640x480@60",))
    with pytest.raises(VideoError) as bad:
        _plan(PlatformVideo.of(aspect="16:9"), role)
    check_in("has no mode among the modes of the board", str(bad.value))
    check_in("640x480@60 (4:3)", str(bad.value))


def test_a_size_finds_the_mode_in_the_catalog() -> None:
    """O tamanho 800x600 dá o modo do catálogo."""
    plan = _plan(PlatformVideo.of(width=800, height=600))
    check_equal(plan.mode.name, "800x600@60")


def test_a_size_prefers_the_default_and_the_listed_refresh() -> None:
    """Entre duas taxas de um tamanho, vence a que a placa lista."""
    check_equal(
        _plan(PlatformVideo.of(width=640, height=480)).mode.name, "640x480@60"
    )
    request = PlatformVideo.of(
        width=640, height=480, refresh_hz=85, outside_manual=True
    )
    check_equal(_plan(request).mode.name, "640x480@85")


def test_a_size_that_is_not_in_the_catalog_lists_the_known_modes() -> None:
    """A mensagem cita o que o catálogo tem."""
    with pytest.raises(VideoError) as bad:
        _plan(PlatformVideo.of(width=320, height=200))
    check_in("io.video 320x200 is not in video-modes.yaml", str(bad.value))
    check_in("640x480@60", str(bad.value))


def test_the_aspect_must_match_the_size() -> None:
    """1280x720 é 16:9, então pedir 4:3 para ele é recusado."""
    request = PlatformVideo.of(width=1280, height=720, aspect="4:3")
    with pytest.raises(VideoError) as bad:
        _plan(request)
    check_equal(str(bad.value), "io.video 1280x720 is 16:9, not 4:3")


def test_the_aspect_is_reduced_to_lowest_terms() -> None:
    """1280x1024 é 5:4, que nenhuma proporção aceita cobre."""
    check_equal(aspect_of(1280, 1024), "5:4")
    check_equal(aspect_of(1920, 1080), "16:9")


def test_a_mode_outside_the_manual_needs_the_mark() -> None:
    """1024x768 existe no catálogo, mas a placa não o lista."""
    request = PlatformVideo.of(width=1024, height=768)
    with pytest.raises(VideoError) as bad:
        _plan(request)
    check_in("not in the modes of the board", str(bad.value))
    check_in("outside_manual: true", str(bad.value))
    marked = PlatformVideo.of(width=1024, height=768, outside_manual=True)
    plan = _plan(marked)
    check_equal(plan.mode.name, "1024x768@60")
    check_in("outside the manual of the board", plan.warnings[0])


def test_the_channel_bits_cannot_exceed_the_board() -> None:
    """Uma placa de 4 bits recusa 8 bits por canal."""
    role = VideoRole("vga", 4, "VGA", "640x480@60", ("640x480@60",))
    with pytest.raises(VideoError) as bad:
        _plan(PlatformVideo.of(channel_bits=8), role)
    check_equal(
        str(bad.value),
        "io.video channel_bits 8 exceeds the 4 bits per channel of the board",
    )
    check_equal(_plan(PlatformVideo.of(channel_bits=4), role).channel_bits, 4)
    check_equal(_plan(PlatformVideo.of(channel_bits=4)).channel_bits, 4)


def test_the_framebuffer_cannot_exceed_the_visible_area() -> None:
    """Um framebuffer 800x600 não cabe em um modo 640x480."""
    with pytest.raises(VideoError) as bad:
        _plan(PlatformVideo.of(fb_width=800, fb_height=600))
    check_in("framebuffer 800x600 is larger", str(bad.value))


def test_the_refresh_alone_cannot_choose_a_mode() -> None:
    """A taxa de atualização só restringe tamanho ou proporção."""
    with pytest.raises(VideoError):
        resolve_mode(ROLE, _modes(), PlatformVideo.of(refresh_hz=60))


def test_the_generics_describe_the_timing() -> None:
    """O top recebe os totais, o sync, a polaridade e o quadro."""
    plan = _plan(PlatformVideo.of(aspect="16:9", fb_width=320, fb_height=200))
    generics = dict(line.split(" => ") for line in plan.generics())
    check_equal(generics["video_kind"], '"vga"')
    check_equal(generics["video_channel_bits"], "8")
    check_equal(generics["video_fb_width"], "320")
    check_equal(generics["video_fb_height"], "200")
    check_equal(generics["video_h_total"], "1650")
    check_equal(generics["video_h_sync"], "40")
    check_equal(generics["video_h_front_porch"], "110")
    check_equal(generics["video_h_back_porch"], "220")
    check_equal(generics["video_h_visible"], "1280")
    check_equal(generics["video_h_sync_positive"], "true")
    check_equal(generics["video_v_total"], "750")
    check_equal(generics["video_v_sync"], "5")
    check_equal(generics["video_pixel_format"], '"indexed"')
    check_equal(generics["video_scale"], "3")
    check_equal(len(generics), 18)
    check_equal(plan.framebuffer_bits, 320 * 200 * 8)


def _check(
    root: Path,
    platform: dict[str, Any],
    board: dict[str, Any] | None = None,
) -> list[str]:
    """Monta o catálogo e retorna as mensagens da plataforma."""
    write_video_catalog(root, board)
    return [f"{f.rule} {f}" for f in check_platform(platform, root)]


def test_a_clean_video_platform_passes(tmp_path: Path) -> None:
    """O modo padrão a 25 MHz cabe no PLL e na memória."""
    check_equal(
        _check(tmp_path, video_platform(fb_width=160, fb_height=100)), []
    )


def test_a_platform_without_video_ignores_the_catalog(tmp_path: Path) -> None:
    """Uma placa com vídeo e uma plataforma que não o pede."""
    check_equal(_check(tmp_path, fresh_platform()), [])


def test_v20_a_board_without_video(tmp_path: Path) -> None:
    """Pedir vídeo em uma placa que não o tem é um erro."""
    board = fresh_board()
    found = _check(tmp_path, video_platform(), board)
    check_equal(found, ["V20 E io.video asked but board 'bd' has no io.video"])


def test_v20_a_catalog_without_the_mode(tmp_path: Path) -> None:
    """O modo da placa que falta no catálogo é citado."""
    modes = video_modes()
    del modes["modes"]["640x480@60"]
    write_video_catalog(tmp_path, modes=modes)
    found = check_platform(video_platform(), tmp_path)
    check_equal([f.rule for f in found], ["V20"])
    check_in("names mode 640x480@60", found[0].text)


def test_v20_the_mismatched_aspect_is_an_error(tmp_path: Path) -> None:
    """A mensagem diz qual é de fato a proporção do tamanho."""
    request = video_platform(width=800, height=600, aspect="16:9")
    check_equal(
        _check(tmp_path, request),
        ["V20 E io.video 800x600 is 4:3, not 16:9"],
    )


def test_v20_outside_the_manual_warns_when_marked(tmp_path: Path) -> None:
    """A marca transforma o erro em aviso."""
    request = video_platform(
        width=1024,
        height=768,
        outside_manual=True,
        fb_width=160,
        fb_height=100,
    )
    found = _check(tmp_path, request)
    check_equal(len(found), 2)
    check(found[0].startswith("V20 W io.video mode 1024x768@60 is outside"))
    check(found[1].startswith("V21 E pixel clock 65"))


def test_v20_channel_bits_above_the_board(tmp_path: Path) -> None:
    """Uma placa de 4 bits recusa 8 bits por canal."""
    found = _check(
        tmp_path,
        video_platform(channel_bits=8, fb_width=160, fb_height=100),
        video_board(bits=4),
    )
    check_equal(len(found), 1)
    check_in("exceeds the 4 bits per channel", found[0])


def test_v21_the_pll_cannot_make_the_pixel_clock(tmp_path: Path) -> None:
    """74,25 MHz não divide inteiro nenhum VCO a partir de 50 MHz."""
    found = _check(
        tmp_path, video_platform(aspect="16:9", fb_width=160, fb_height=100)
    )
    check_equal(len(found), 1)
    check(found[0].startswith("V21 E pixel clock 74.25 MHz of mode 1280x720"))
    check_in("from this reference", found[0])


def test_v21_names_the_other_clocks_when_they_are_the_cause(
    tmp_path: Path,
) -> None:
    """Clock de pixel que o PLL gera só, mas não com a plataforma."""
    board = video_board()
    platform = video_platform(fb_width=160, fb_height=100)
    platform["clocks"]["core"] = {"mhz": 33, "phase_ps": 0}
    found = _check(tmp_path, platform, board)
    check_equal(len(found), 1)
    check_in("together with the other clocks of the platform", found[0])


def test_v22_the_framebuffer_does_not_fit(tmp_path: Path) -> None:
    """320x200 indexado mais a paleta pede 57 blocos, e existem 50."""
    board = video_board(blocks=50)
    request = video_platform(fb_width=320, fb_height=200)
    found = _check(tmp_path, request, board)
    check_equal(len(found), 1)
    check(found[0].startswith("V22 E framebuffer 320x200 at 8 bits per"))
    check_in("plus a palette of 256 entries", found[0])
    check_in("needs 57 memory blocks but only 50 of 50 are free", found[0])


def test_v22_the_direct_format_has_no_palette(tmp_path: Path) -> None:
    """160x100 direto com 8 bits por canal são 32 bits por pixel."""
    board = video_board(blocks=50)
    request = video_platform(
        fb_width=160, fb_height=100, pixel_format="direct"
    )
    found = _check(tmp_path, request, board)
    check_equal(len(found), 1)
    check_in("at 32 bits per pixel needs 56 memory blocks", found[0])
    check("palette" not in found[0])


def test_v22_the_framebuffer_must_fit_the_window(tmp_path: Path) -> None:
    """O padrão 640x480 indexado ocupa mais palavras que a janela."""
    found = _check(tmp_path, video_platform())
    check_equal(len(found), 1)
    check(found[0].startswith("V22 E framebuffer 640x480 at 8 bits per"))
    check_in("takes 76800 words but the window", found[0])


def test_the_indexed_format_is_the_default() -> None:
    """Oito bits por pixel e uma paleta de 256 cores."""
    plan = _plan(PlatformVideo.of(fb_width=320, fb_height=200))
    check_equal(plan.pixel_format, "indexed")
    check_equal(plan.pixel_bits, 8)
    check_equal(plan.framebuffer_bits, 320 * 200 * 8)
    check_equal(plan.palette_bits, 256 * 3 * 8)
    check_equal(plan.memory_bits, 320 * 200 * 8 + 256 * 24)


def test_the_direct_format_has_the_storage_of_the_entity() -> None:
    """Três canais em 16 bits se couberem, senão em 32, sem paleta."""
    narrow = VideoRole("vga", 4, "VGA", "640x480@60", ("640x480@60",))
    four = _plan(
        PlatformVideo.of(pixel_format="direct", channel_bits=4), narrow
    )
    check_equal(four.pixel_bits, 16)
    check_equal(four.palette_bits, 0)
    check_equal(four.framebuffer_bits, 640 * 480 * 16)
    eight = _plan(PlatformVideo.of(pixel_format="direct"))
    check_equal(eight.pixel_bits, 32)
    check_equal(eight.memory_bits, 640 * 480 * 32)


def test_the_indexed_palette_follows_the_channel_width() -> None:
    """A paleta de uma placa de 4 bits tem entradas de 12 bits."""
    narrow = VideoRole("vga", 4, "VGA", "640x480@60", ("640x480@60",))
    plan = _plan(PlatformVideo.of(fb_width=320, fb_height=200), narrow)
    check_equal(plan.pixel_bits, 8)
    check_equal(plan.palette_bits, 256 * 12)


def test_the_scale_is_the_largest_that_fits() -> None:
    """320x200 dobra em 640x480, e o padrão 640x480 fica em um."""
    check_equal(_plan(PlatformVideo.of(fb_width=320, fb_height=200)).scale, 2)
    check_equal(_plan(PlatformVideo()).scale, 1)
    wide = _plan(PlatformVideo.of(aspect="16:9", fb_width=320, fb_height=200))
    check_equal(wide.scale, 3)


def test_a_scale_is_taken_when_it_fits() -> None:
    """Uma escala menor é respeitada e uma maior é recusada."""
    check_equal(
        _plan(PlatformVideo.of(fb_width=320, fb_height=200, scale=1)).scale, 1
    )
    with pytest.raises(VideoError) as bad:
        _plan(PlatformVideo.of(fb_width=320, fb_height=200, scale=3))
    check_in("scale 3 makes the 320x200 framebuffer larger", str(bad.value))


def test_the_format_and_the_scale_are_read_from_the_platform() -> None:
    """`pixel_format` e `scale` chegam ao pedido."""
    request = _platform_video("io: {video: {pixel_format: direct, scale: 2}}")
    check_equal(request, PlatformVideo.of(pixel_format="direct", scale=2))
    with pytest.raises(SchemaError) as bad:
        _platform_video("io: {video: {pixel_format: rgb}}")
    check(any("pixel_format" in problem for problem in bad.value.problems))


def test_the_entity_generics_use_the_names_of_the_video_entity() -> None:
    """Os nomes são os generics de `video` no Peripherals."""
    plan = _plan(PlatformVideo.of(fb_width=320, fb_height=200))
    generics = dict(line.split(" => ") for line in plan.entity_generics())
    check_equal(generics["pixel_format"], '"indexed"')
    check_equal(generics["scale"], "2")
    check_equal(generics["fb_width"], "320")
    check_equal(generics["channel_bits"], "8")
    check_equal(generics["h_visible"], "640")
    check_equal(generics["v_sync_positive"], "false")
    check_equal(len(generics), 15)


def test_v22_a_smaller_framebuffer_fits(tmp_path: Path) -> None:
    """A correção sugerida pela mensagem funciona."""
    board = video_board(blocks=100)
    found = _check(
        tmp_path, video_platform(fb_width=160, fb_height=100), board
    )
    check_equal(found, [])


def _video_problems(root: Path) -> list[str]:
    """Lista os problemas do catálogo que tratam de vídeo."""
    problems = check_catalog(Catalog.for_root(root))
    return [problem for problem in problems if "video" in problem]


def test_the_catalog_check_wants_the_modes(tmp_path: Path) -> None:
    """Um modo da placa que falta no catálogo é um problema dele."""
    write_video_catalog(tmp_path)
    check_equal(_video_problems(tmp_path), [])
    modes = video_modes()
    del modes["modes"]["800x600@60"]
    write(tmp_path / "boards" / "video-modes.yaml", modes)
    check_equal(
        _video_problems(tmp_path),
        [
            "board bd: io.video.modes cites 800x600@60, which is not in "
            "video-modes.yaml"
        ],
    )


def test_the_catalog_check_wants_the_video_pins(tmp_path: Path) -> None:
    """O prefixo dos sinais de vídeo tem de existir nos pinos."""
    board = video_board()
    board["io"]["video"]["signals"] = "HDMI"
    write_video_catalog(tmp_path, board)
    check_equal(
        _video_problems(tmp_path),
        ["board bd: io.video cites HDMI_, which is not in pins"],
    )


def test_an_invalid_catalog_of_modes_is_reported(tmp_path: Path) -> None:
    """A verificação do catálogo e a regra V1 leem o mesmo arquivo."""
    modes = video_modes()
    modes["modes"]["640x480@60"]["horizontal"]["total"] = 1
    write_video_catalog(tmp_path, modes=modes)
    check(
        any(
            "horizontal.total is 1" in problem
            for problem in check_catalog(Catalog.for_root(tmp_path))
        )
    )
    found = check_platform(video_platform(), tmp_path)
    check_equal(found[0].rule, "V1")
    check_in("video-modes.yaml is invalid", found[0].text)
