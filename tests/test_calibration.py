"""calibration: perfis, passos do harness e ajuste, sem Quartus."""

import fcntl
import os
import stat
from pathlib import Path
from typing import Any

import pytest
import yaml
from support import check, check_equal, check_in, check_not_in

from riscv_tools import calibration as cal
from riscv_tools import cli
from riscv_tools import fit_estimate as fe
from riscv_tools.calibration import harness
from riscv_tools.lock_file import NotALockError

MAX_ROUNDING_PCT = 0.1
PLATFORM: dict[str, Any] = {
    "platform": "demo",
    "core": {"xlen": 32, "base": "I", "extensions": ["M", "Interrupts"]},
    "interrupts": {"plic": {"priority_bits": 3}},
    "peripherals": {
        "UART": {"base": 1, "size": 16},
        "CLINT": {"base": 2, "size": 16},
        "PLIC": {"base": 3, "size": 16},
    },
    "memory": {
        "boot": {"base": 0, "size": 4096},
        "instructions": [
            {
                "type": "onchip",
                "base": 4096,
                "size": 4096,
                "on_bus": False,
                "cache": {"size_bits": 32768},
            }
        ],
        "data": [
            {
                "type": "onchip",
                "base": 8192,
                "size": 4096,
                "on_bus": False,
            }
        ],
    },
    "generate": {"vhdl": {"path": "demo/pkg.vhd"}},
}
PLAN: dict[str, Any] = {
    "family": "demo",
    "unit": "alm",
    "project": {
        "platform": "demo/platform.yaml",
        "synth": "demo/synth.tcl",
        "qsf": "demo/demo.qsf",
        "seed": 5,
    },
    "bits_per_block": 10240,
    "reference_kbit": 32,
    "fixed": {"peripherals.UART": 0.0},
    "known_fit": {"profile": "full", "alms": [900, 1100]},
    "profiles": [
        {"id": "base", "group": 1, "profile": "rv32i"},
        {"id": "mul", "group": 2, "profile": "rv32im"},
        {"id": "zmmul", "group": 2, "profile": "rv32i_zmmul"},
        {"id": "csr", "group": 3, "profile": "rv32im_zicsr"},
        {
            "id": "ic8",
            "group": 7,
            "profile": "rv32im_zicsr",
            "icache_kbit": 8,
        },
        {
            "id": "ic128",
            "group": 7,
            "profile": "rv32im_zicsr",
            "icache_kbit": 128,
        },
        {
            "id": "ic64",
            "group": 7,
            "profile": "rv32im_zicsr",
            "icache_kbit": 64,
            "holdout": True,
        },
        {"id": "full", "group": 5, "profile": "rv32im_zicsr", "holdout": True},
    ],
}
PACKAGE = (
    "package demo_pkg is\n"
    "\t-- Base.\n\tconstant A : natural := 1;\n"
    "end package demo_pkg;\n"
)
REFERENCE = PACKAGE.replace(
    "end package",
    "\t-- So com interrupcoes.\n\tconstant PLIC_ADDR_WIDTH : natural := 20;\n"
    "end package",
)


def write_plan(tmp_path: Path) -> Path:
    """Escreve a lista de perfis de demonstração."""
    path = tmp_path / "plan.yaml"
    path.write_text(yaml.safe_dump(PLAN), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "name, base, extensions",
    [
        ("rv32i", "rv32i", set[str]()),
        ("rv32em", "rv32e", {"M"}),
        (
            "rv32im_zicclsm_zicntr_zihpm_zifencei",
            "rv32i",
            {"M", "Zicclsm", "Zicntr", "Zihpm", "Zifencei"},
        ),
        ("rv32i_zmmul", "rv32i", {"Zmmul"}),
        ("rv64i", "rv64i", set[str]()),
        ("rv64em_zicsr", "rv64e", {"M", "Zicsr"}),
        ("rv32imb_zifencei_zce", "rv32i", {"M", "B", "Zifencei", "Zce"}),
    ],
)
def test_profile_names_are_split(
    name: str, base: str, extensions: set[str]
) -> None:
    """Os nomes de perfil são separados em base e extensões."""
    check_equal(cal.parse_profile_name(name), (base, frozenset(extensions)))


@pytest.mark.parametrize("name", ["rv128i", "rv32ix", "rv32i_zfoo"])
def test_unknown_profile_names_are_refused(name: str) -> None:
    """Bases, letras e extensões desconhecidas são recusadas."""
    with pytest.raises(ValueError, match="unknown"):
        cal.parse_profile_name(name)


def test_the_plan_is_read_and_checked(tmp_path: Path) -> None:
    """O plano é lido e um id repetido é recusado."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    check_equal(len(plan.profiles), 8)
    check(plan.profiles[-1].holdout)
    PLAN["profiles"].append(dict(PLAN["profiles"][0]))
    try:
        with pytest.raises(ValueError, match="repeated"):
            cal.load_profile_list(write_plan(tmp_path))
    finally:
        PLAN["profiles"].pop()


def test_the_spec_takes_hpm_from_the_generics() -> None:
    """O tamanho do Zihpm de uma especificação vem dos generics."""
    definition = cal.ProfileDef(
        "x",
        4,
        "rv32im_zicntr_zihpm",
        generics={"HPM_COUNTERS": 4, "HPM_WIDTH": 40},
    )
    spec = cal.spec_of(definition)
    check_equal((spec.hpm.counters, spec.hpm.width), (4, 40))


def test_apply_profile_drops_the_interrupts_without_the_extra(
    tmp_path: Path,
) -> None:
    """Sem Interrupts, a seção, o CLINT e o PLIC são removidos."""
    path = tmp_path / "platform.yaml"
    path.write_text(yaml.safe_dump(PLATFORM), encoding="utf-8")
    definition = cal.ProfileDef(
        "x", 1, "rv32i", caches=cal.CacheSizes(icache_kbit=8, dcache_kbit=16)
    )
    harness.apply_profile(path, definition)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    check_equal(data["core"], {"xlen": 32, "base": "I", "extensions": []})
    check_not_in("profile", data)
    check_not_in("extras", data)
    check("interrupts" not in data)
    check_equal(list(data["peripherals"]), ["UART"])
    memory = data["memory"]
    check_equal(memory["instructions"][0]["cache"]["size_bits"], 8192)
    check_equal(memory["data"][0]["cache"]["size_bits"], 16384)


def test_apply_profile_keeps_the_interrupts_with_the_extra(
    tmp_path: Path,
) -> None:
    """Com o extra Interrupts, a seção e os slots permanecem."""
    path = tmp_path / "platform.yaml"
    path.write_text(yaml.safe_dump(PLATFORM), encoding="utf-8")
    definition = cal.ProfileDef("x", 1, "rv32im", extras=("Interrupts",))
    harness.apply_profile(path, definition)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    check_in("interrupts", data)
    check_equal(len(data["peripherals"]), 3)


def test_complete_package_adds_only_the_missing_constants(
    tmp_path: Path,
) -> None:
    """Só as constantes que faltam no pacote são adicionadas."""
    package = tmp_path / "pkg.vhd"
    package.write_text(PACKAGE, encoding="utf-8")
    added = harness.complete_package(package, REFERENCE)
    check_equal(added, ["PLIC_ADDR_WIDTH"])
    text = package.read_text(encoding="utf-8")
    check_in("-- So com interrupcoes.", text)
    check(text.rstrip().endswith("end package demo_pkg;"))
    check_equal(harness.complete_package(package, REFERENCE), [])


def test_the_sources_hash_follows_the_sources(tmp_path: Path) -> None:
    """O hash muda com um fonte listado no arquivo de configuração."""
    (tmp_path / "a.vhd").write_text("a", encoding="utf-8")
    qsf = tmp_path / "p.qsf"
    qsf.write_text(
        "set_global_assignment -name VHDL_FILE a.vhd\n", encoding="utf-8"
    )
    first = harness.sources_hash(tmp_path, qsf, [])
    (tmp_path / "a.vhd").write_text("b", encoding="utf-8")
    check(harness.sources_hash(tmp_path, qsf, []) != first)


def synthetic_record(
    definition: cal.ProfileDef,
    coefficients: dict[str, float | None],
) -> dict[str, Any]:
    """Monta o registro que os coeficientes da própria tabela dariam."""
    spec = cal.spec_of(definition)
    table = fe.CalibrationTable("demo", "alm", coefficients)
    logic, _ = fe.estimate_logic(spec, table, 10240)
    return {
        "id": definition.id,
        "tool": "Quartus fake",
        "sources_hash": "h",
        "revisions": {"Core": "abc"},
        "result": {"logic": round(logic)},
    }


def test_the_fit_recovers_known_coefficients(tmp_path: Path) -> None:
    """O ajuste recupera os coeficientes que geraram os dados."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    truth: dict[str, float | None] = {
        "core.rv32i": 1000.0,
        "extensions.Zmmul": 100.0,
        "extensions.M": 50.0,
        "extensions.Zicsr": 30.0,
        "cache.icache.c0": -64.0,
        "cache.icache.c1": 2.0,
        "cache.dcache.c0": -96.0,
        "cache.dcache.c1": 3.0,
    }
    records = {d.id: synthetic_record(d, truth) for d in plan.profiles}
    content = cal.fit_table(plan, records)
    flat = fe.flatten(content["coefficients"])
    check_equal(flat["core.rv32i"], 1000.0)
    check_equal(flat["extensions.M"], 50.0)
    check_equal(flat["cache.icache.c1"], 2.0)
    check_equal(flat["cache.icache.c0"], -64.0)
    check(flat["extensions.Zicntr"] is None)
    check_equal(content["error"]["holdout"], ["ic64", "full"])
    check(content["error"]["max_pct"] < MAX_ROUNDING_PCT)
    check_equal(content["error"]["rms_pct"], 0.0)
    check(content["known_fit_check"]["ratio_mid"] > 0)
    check_equal(content["absorbed"], ["peripherals.UART"])


def test_the_fit_needs_a_measured_profile(tmp_path: Path) -> None:
    """Um ajuste sem nenhum registro é um erro."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    with pytest.raises(ValueError, match="no measured"):
        cal.fit_table(plan, {})


def test_the_table_written_by_the_fit_loads_back(tmp_path: Path) -> None:
    """O arquivo do ajuste é uma tabela válida ao estimador."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    truth: dict[str, float | None] = {
        "core.rv32i": 1000.0,
        "extensions.Zmmul": 100.0,
        "extensions.M": 50.0,
        "extensions.Zicsr": 30.0,
        "cache.icache.c1": 2.0,
        "cache.dcache.c1": 3.0,
    }
    records = {d.id: synthetic_record(d, truth) for d in plan.profiles}
    target = tmp_path / "demo.yaml"
    cal.write_table(cal.fit_table(plan, records), target)
    table = fe.load_table(target, fe.DEFAULT_VOCABULARY)
    # Sem os termos c0 a cache de referência fica dentro do núcleo.
    check_equal(table.coefficients["core.rv32i"], 1160.0)
    check(table.logic_error_enabled)


def write_fake_tools(tmp_path: Path) -> tuple[list[str], Path]:
    """Escreve um riscv-tools falso e um quartus_sh falso."""
    generator = tmp_path / "fake_rt.py"
    generator.write_text(
        "import sys, yaml, pathlib\n"
        "a = sys.argv\n"
        "root = pathlib.Path(a[a.index('--root') + 1])\n"
        "if 'generate' in a and 'board' in a:\n"
        "    out = pathlib.Path(a[a.index('--out') + 1]) / 'demo-board'\n"
        "    out.mkdir(parents=True)\n"
        "    (out / 'demo_board.qpf').write_text('qpf')\n"
        "    (out / 'demo_board.qsf').write_text(\n"
        "        'set_global_assignment -name VHDL_FILE "
        "../../demo/pkg.vhd\\n')\n"
        "    sys.exit(0)\n"
        "plat = root / a[a.index('--platform') + 1]\n"
        "d = yaml.safe_load(plat.read_text())\n"
        "pkg = root / d['generate']['vhdl']['path']\n"
        "pkg.parent.mkdir(parents=True, exist_ok=True)\n"
        "body = '\\tconstant A : natural := 1;\\n'\n"
        "if 'interrupts' in d:\n"
        "    body += '\\tconstant PLIC_ADDR_WIDTH : natural := 20;\\n'\n"
        "pkg.write_text('package p is\\n' + body + 'end package p;\\n')\n",
        encoding="utf-8",
    )
    quartus = tmp_path / "fake_quartus.sh"
    quartus.write_text(
        "#!/bin/sh\n"
        "mkdir -p output_files\n"
        'if [ "$5" = fit ] || [ "$4" = fit ] || [ "$3" = fit ]; then\n'
        "printf 'Fitter Status : Successful - now\\n"
        "Logic utilization (in ALMs) : 1,000 / 2,000 ( 50 %% )\\n"
        "Total registers : 7\\n' > output_files/demo.fit.summary\n"
        "printf '; Fitter Summary ;\\n' > output_files/demo.fit.rpt\n"
        "fi\n"
        "printf '; Analysis & Synthesis Resource Usage Summary ;\\n"
        "+---+---+\\n; Resource ; Usage ;\\n+---+---+\\n"
        "; Estimate of Logic utilization (ALMs needed) ; 1234 ;\\n"
        "; I/O pins ; 93 ;\\n+---+---+\\n"
        "; Analysis & Synthesis Summary ;\\n+---+---+\\n"
        "; Analysis & Synthesis Status ; Successful - now ;\\n"
        "; Quartus Prime Version ; 25.1 ;\\n+---+---+\\n'"
        " > output_files/demo.map.rpt\n",
        encoding="utf-8",
    )
    quartus.chmod(quartus.stat().st_mode | stat.S_IXUSR)
    return ["python3", str(generator)], quartus


def make_project(tmp_path: Path) -> Path:
    """Escreve um projeto mínimo com os arquivos que o harness lê."""
    root = tmp_path / "project"
    (root / "demo").mkdir(parents=True)
    (root / "demo" / "platform.yaml").write_text(
        yaml.safe_dump(PLATFORM), encoding="utf-8"
    )
    (root / "demo" / "demo.qsf").write_text(
        "set_global_assignment -name VHDL_FILE pkg.vhd\n", encoding="utf-8"
    )
    (root / "demo" / "synth.tcl").write_text("# tcl\n", encoding="utf-8")
    return root


def test_the_harness_measures_and_resumes(tmp_path: Path) -> None:
    """O harness mede, registra e pula um registro que está atual."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    riscv_tools, quartus = write_fake_tools(tmp_path)
    root = make_project(tmp_path)
    messages: list[str] = []
    settings = cal.Settings(
        project=root,
        work_dir=tmp_path / "work",
        out_dir=tmp_path / "raw",
        lock=tmp_path / "q.lock",
        tools=cal.Tools(tuple(riscv_tools), str(quartus)),
        run=cal.RunOptions(log=messages.append),
    )
    first = cal.run_all(plan, settings, ["base"])
    check_equal(first, {"base": "measured"})
    record = yaml.safe_load((tmp_path / "raw" / "base.yaml").read_text())
    check_equal(record["result"]["logic"], 1234)
    check_equal(record["seed"], 5)
    check_equal(record["added_constants"], ["PLIC_ADDR_WIDTH"])
    check_equal(record["tool"], "Quartus 25.1")
    check_equal(len(record["sources_hash"]), 64)
    check(not (tmp_path / "work" / "base").exists())
    check_equal(cal.run_all(plan, settings, ["base"]), {"base": "current"})
    with pytest.raises(ValueError, match="unknown profile id"):
        cal.run_all(plan, settings, ["nope"])


def test_a_generated_project_is_compiled_with_the_single_script(
    tmp_path: Path,
) -> None:
    """Um plano de placa gera seu projeto e roda o `compile.tcl`."""
    data = dict(PLAN)
    data["project"] = {
        "platform": "demo/platform.yaml",
        "board": "demo-board",
        "targets": ["soc", "demo_map"],
        "seed": 7,
    }
    path = tmp_path / "board_plan.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    plan = cal.load_profile_list(path)
    check_equal(plan.board, "demo-board")
    check_equal(plan.targets, ("soc", "demo_map"))
    riscv_tools, quartus = write_fake_tools(tmp_path)
    settings = cal.Settings(
        project=make_project(tmp_path),
        work_dir=tmp_path / "work",
        out_dir=tmp_path / "raw",
        lock=tmp_path / "q.lock",
        tools=cal.Tools(tuple(riscv_tools), str(quartus)),
        run=cal.RunOptions(stop_after="fit"),
    )
    check_equal(cal.run_all(plan, settings, ["base"]), {"base": "measured"})
    record = yaml.safe_load((tmp_path / "raw" / "base.yaml").read_text())
    check_equal(record["seed"], 7)
    check_equal(record["result"]["logic"], 1234)
    check_equal(record["fit_result"]["logic"], 1000)
    check_in("compile.tcl", " ".join(record["command"]))
    check_equal(record["command"][-3:], ["demo_board", "7", "fit"])
    check_equal(cal.run_all(plan, settings, ["base"]), {"base": "current"})
    settings_map = cal.Settings(
        project=settings.project,
        work_dir=settings.work_dir,
        out_dir=settings.out_dir,
        lock=settings.lock,
        tools=settings.tools,
    )
    check_equal(cal.run_all(plan, settings_map, ["base"]), {"base": "current"})


def test_a_project_needs_a_board_or_a_script(tmp_path: Path) -> None:
    """Um plano sem placa e sem script é recusado."""
    data = dict(PLAN)
    data["project"] = {"platform": "demo/platform.yaml"}
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="incomplete profile list"):
        cal.load_profile_list(path)


def test_the_ratio_comes_from_the_records_with_a_fit(tmp_path: Path) -> None:
    """A razão entre fit e síntese é a média dos perfis com fit."""
    plan = cal.load_profile_list(write_plan(tmp_path))

    def record(name: str, mapped: int, fitted: int | None) -> dict[str, Any]:
        data: dict[str, Any] = {"id": name, "result": {"logic": mapped}}
        if fitted is not None:
            data["fit_result"] = {"logic": fitted}
        return data

    records = {
        "base": record("base", 1000, 800),
        "mul": record("mul", 2000, 1700),
        "csr": record("csr", 3000, None),
    }
    ratio_check = cal.fit_ratio_check(plan, records)
    if ratio_check is None:
        pytest.fail("no ratio from the records with a fit")
    check_equal(ratio_check["ratio_low"], 0.8)
    check_equal(ratio_check["ratio_high"], 0.85)
    check_equal(ratio_check["ratio_mid"], 0.825)
    check_equal(sorted(ratio_check["profiles"]), ["base", "mul"])
    check_equal(cal.fit_ratio_check(plan, {"csr": records["csr"]}), None)


def test_a_failed_synthesis_names_the_profile(tmp_path: Path) -> None:
    """Uma síntese que falha é um erro que cita o perfil."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    riscv_tools, _ = write_fake_tools(tmp_path)
    broken = tmp_path / "broken.sh"
    broken.write_text("#!/bin/sh\necho boom\nexit 3\n", encoding="utf-8")
    broken.chmod(broken.stat().st_mode | stat.S_IXUSR)
    settings = cal.Settings(
        project=make_project(tmp_path),
        work_dir=tmp_path / "work",
        out_dir=tmp_path / "raw",
        lock=tmp_path / "q.lock",
        tools=cal.Tools(tuple(riscv_tools), str(broken)),
    )
    with pytest.raises(RuntimeError, match="base: synthesis failed"):
        cal.run_all(plan, settings, ["base"])


def test_the_machine_lock_is_exclusive(tmp_path: Path) -> None:
    """Um segundo dono da trava precisa esperar."""
    lock = tmp_path / "q.lock"
    waited: list[str] = []
    with cal.machine_lock(lock, waited.append):
        other = lock.open("a")
        with pytest.raises(BlockingIOError):
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        other.close()
    check_equal(waited, [])


def test_a_table_is_verified_on_another_device(tmp_path: Path) -> None:
    """O perfil âncora desconta a diferença vinda do topo."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    coefficients: dict[str, float | None] = {
        "core.rv32i": 1000.0,
        "extensions.M": 200.0,
        "extensions.Zicsr": 100.0,
    }
    table = fe.CalibrationTable("demo", "alm", coefficients)
    records = {
        definition.id: synthetic_record(definition, coefficients)
        for definition in plan.profiles
        if definition.id in ("base", "mul", "csr")
    }
    for item in records.values():
        item["result"]["logic"] += 300
    records["csr"]["result"]["logic"] += 30
    content = cal.verify_table(plan, table, records, "base")
    check_equal(content["shift"], 300.0)
    check_equal(content["profiles"], 3)
    csr = next(r for r in content["residuals"] if r["id"] == "csr")
    check_equal(csr["anchored_error_pct"], -1.84)
    check(content["max_pct"] > content["anchored_max_pct"])
    with pytest.raises(ValueError, match="no record"):
        cal.verify_table(plan, table, records, "nope")


def test_the_table_ratio_is_fit_over_synthesis(tmp_path: Path) -> None:
    """Um fit menor que a síntese dá uma razão abaixo de um."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    coefficients: dict[str, float | None] = {"core.rv32i": 1000.0}
    records = {
        definition.id: synthetic_record(definition, coefficients)
        for definition in plan.profiles
        if definition.id == "base"
    }
    records["base"]["fit_result"] = {"logic": 880}
    content = cal.fit_table(plan, records)
    check_equal(content["error"]["map_to_fit_ratio"], 0.88)
    table = fe.table_from_mapping(content, fe.DEFAULT_VOCABULARY)
    spec = cal.spec_of(plan.profiles[0])
    total, _ = fe.estimate_logic(spec, table, 10240)
    ratio = table.map_to_fit_ratio
    if ratio is None:
        pytest.fail("the table has no ratio")
    check_equal(round(total * ratio), 880)


def test_a_profile_outside_the_domain_is_neither_fitted_nor_counted(
    tmp_path: Path,
) -> None:
    """Um perfil marcado como fora mantém o resíduo, mas não o peso."""
    data = dict(PLAN)
    profiles = [dict(item) for item in PLAN["profiles"]]
    for item in profiles:
        if item["id"] == "ic128":
            item["outside"] = True
    data["profiles"] = profiles
    path = tmp_path / "outside.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    plan = cal.load_profile_list(path)
    coefficients: dict[str, float | None] = {
        "core.rv32i": 1000.0,
        "extensions.M": 200.0,
        "extensions.Zicsr": 100.0,
        "cache.icache.c1": 2.0,
        "cache.icache.c0": -64.0,
    }
    records = {d.id: synthetic_record(d, coefficients) for d in plan.profiles}
    records["ic128"]["result"]["logic"] += 5000
    content = cal.fit_table(plan, records)
    check_equal(content["error"]["outside"], ["ic128"])
    check(content["error"]["rms_pct"] < 1.0)


@pytest.mark.parametrize(
    ("command", "missing"),
    [
        (["fit"], "--table"),
        (["verify"], "--table"),
        (["verify", "--table", "t.yaml"], "--output"),
    ],
)
def test_fit_and_verify_ask_for_the_files_they_need(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: list[str],
    missing: str,
) -> None:
    """A falta de uma opção de arquivo dá mensagem, não traceback."""
    write_plan(tmp_path)
    argv = ["riscv-tools", "--root", str(tmp_path), "calibrate", *command]
    argv += ["--profiles", "plan.yaml", "--raw", "raw"]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        cli.main()
    check_equal(stop.value.code, 1)
    check_in(f"{command[0]} needs {missing}", capsys.readouterr().err)


def test_the_sources_hash_reads_quoted_and_flagged_files(
    tmp_path: Path,
) -> None:
    """Um `.qsf` manual pode pôr aspas no arquivo ou flags antes."""
    for name in ("a b.vhd", "c.vhd"):
        (tmp_path / name).write_text("a", encoding="utf-8")
    qsf = tmp_path / "p.qsf"
    qsf.write_text(
        'set_global_assignment -name VHDL_FILE "a b.vhd"\n'
        "set_global_assignment -name VHDL_FILE -library work c.vhd\n",
        encoding="utf-8",
    )
    first = harness.sources_hash(tmp_path, qsf, [])
    for name in ("a b.vhd", "c.vhd"):
        (tmp_path / name).write_text("b", encoding="utf-8")
        changed = harness.sources_hash(tmp_path, qsf, [])
        check(changed != first, f"{name} is not in the hash")
        first = changed


def test_a_table_cannot_be_verified_with_the_anchor_alone(
    tmp_path: Path,
) -> None:
    """Um único registro não diz nada sobre a tabela."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    coefficients: dict[str, float | None] = {"core.rv32i": 1000.0}
    table = fe.CalibrationTable("demo", "alm", coefficients)
    records = {
        definition.id: synthetic_record(definition, coefficients)
        for definition in plan.profiles
        if definition.id == "base"
    }
    with pytest.raises(ValueError, match="only the anchor"):
        cal.verify_table(plan, table, records, "base")


def test_the_default_work_folder_is_private_and_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Um nome fixo na pasta temporária comum poderia ser tomado."""
    seen: list[tuple[Path, int]] = []

    def run_all(
        _plan: object, settings: cal.Settings, _only: list[str]
    ) -> dict[str, str]:
        seen.append(
            (settings.work_dir, stat.S_IMODE(settings.work_dir.stat().st_mode))
        )
        return {}

    monkeypatch.setattr(cal, "run_all", run_all)
    write_plan(tmp_path)
    argv = ["riscv-tools", "--root", str(tmp_path), "calibrate", "run"]
    argv += ["--profiles", "plan.yaml", "--raw", "raw"]
    monkeypatch.setattr("sys.argv", argv)
    cli.main()
    cli.main()
    check(seen[0][0] != seen[1][0], "the folder has a fixed name")
    check_equal(seen[0][1], 0o700)
    check(not seen[0][0].exists())


@pytest.mark.parametrize("name", ["../victim", "a/b", "..", ".", "a..b", ""])
def test_a_profile_id_is_not_a_path(tmp_path: Path, name: str) -> None:
    """Um id nomeia uma pasta e um arquivo, nunca uma saída deles."""
    path = tmp_path / "plan.yaml"
    plan = {**PLAN, "profiles": [{**PLAN["profiles"][0], "id": name}]}
    path.write_text(yaml.safe_dump(plan), encoding="utf-8")
    with pytest.raises(ValueError, match="profile id"):
        cal.load_profile_list(path)


@pytest.mark.parametrize("folder", ["work", "raw"])
def test_a_run_stays_in_its_folders(tmp_path: Path, folder: str) -> None:
    """Um link sob o id não é apagado por dentro nem recebe escrita."""
    plan = cal.load_profile_list(write_plan(tmp_path))
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "keep").write_text("keep", encoding="utf-8")
    (tmp_path / folder).mkdir()
    name = "base" if folder == "work" else "base.yaml"
    (tmp_path / folder / name).symlink_to(victim / "keep")
    settings = cal.Settings(
        project=make_project(tmp_path),
        work_dir=tmp_path / "work",
        out_dir=tmp_path / "raw",
        lock=tmp_path / "q.lock",
    )
    with pytest.raises(ValueError, match="not a path inside"):
        cal.run_all(plan, settings, ["base"])
    check_equal((victim / "keep").read_text(encoding="utf-8"), "keep")


@pytest.mark.parametrize("kind", ["link", "fifo"])
def test_the_machine_lock_takes_only_a_file(tmp_path: Path, kind: str) -> None:
    """Um link ou FIFO plantado no lugar da trava é recusado."""
    lock = tmp_path / "q.lock"
    target = tmp_path / "victim"
    if kind == "link":
        lock.symlink_to(target)
    else:
        os.mkfifo(lock)
    with (
        pytest.raises(NotALockError, match="not a regular file"),
        cal.machine_lock(lock),
    ):
        pytest.fail("the lock was taken")
    check_equal(target.exists(), False)
