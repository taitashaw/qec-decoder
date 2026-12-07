import json, pathlib, struct, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
T = ROOT / "tools" / "latency_sim.py"
HDR = "mode,d,rounds,p,seed,decoder,shots,errors,len_errs,overflows,ler,wilson_lo,wilson_hi,eps_round,paired_mismatch_vs_model,stim,pymatching,sinter,git_rev,source\n"


def mk(tmp, rows, clocks=None, res=None):
    """rows: (mode, d, rounds, p, cycles). Writes ler.csv, the tb json files and the build summaries."""
    (tmp / "docs").mkdir()
    (tmp / "v").mkdir()
    lines = [HDR, "cc,3,1,0.01,1,model,10,0,0,0,0,0,0,0,,1,1,1,x,m/ignored\n"]
    for mode, d, r, p, cyc in rows:
        base = f"d{d}_r{r}_p{int(p * 10000):04d}"
        lines.append(f"{mode},{d},{r},{p},1,verilator,{len(cyc)},0,0,0,0,0,0,0,0,1,1,1,x,v/{base}\n")
        (tmp / "v" / f"{base}.json").write_text(json.dumps(
            {"cycles": cyc, "num_edges": 9, "len_err": 0, "overflow": 0}))
        if res is not None:
            (tmp / "v" / f"{base}.res.bin").write_bytes(b"".join(
                struct.pack("<QQ", (c << 32) | 0x200, 0) for c in res(cyc)))
        clk = (clocks or {}).get((d, r), 150)
        (tmp / "docs" / f"build_summary_d{d}_r{r}.txt").write_text(
            f"pl_clk0           requested {clk} MHz, actual {clk}.000000 MHz\n")
    (tmp / "ler.csv").write_text("".join(lines))


def run(tmp, *extra):
    return subprocess.run([sys.executable, str(T), "--csv", str(tmp / "ler.csv"), "--results-root", str(tmp),
                           "--summary-dir", str(tmp / "docs"), "--out-csv", str(tmp / "lat.csv"), *extra],
                          capture_output=True, text=True)


def test_table_and_plot(tmp_path):
    mk(tmp_path, [("cc", 3, 1, 0.01, [9, 9, 10, 12, 30]), ("phen", 7, 7, 0.01, [25, 50, 100])],
       clocks={(7, 7): 125}, res=lambda c: c)
    r = run(tmp_path, "--png", str(tmp_path / "lat.png"))
    assert r.returncode == 0, r.stderr
    lines = (tmp_path / "lat.csv").read_text().splitlines()
    assert lines[0] == "mode,d,rounds,p,shots,min,p50,mean,p99,max,clk_mhz,mean_ns,p99_ns,max_ns,len_err,overflow,source"
    assert lines[1].startswith("cc,3,1,0.01,5,9,")
    assert ",14.0,30,30,150,93.3,200.0,200.0,0,0,v/d3_r1_p0100" in lines[1]
    assert ",58.333,100,100,125,466.7,800.0,800.0,0,0,v/d7_r7_p0100" in lines[2]
    assert (tmp_path / "lat.png").stat().st_size > 0
    assert r.stdout.strip() == ("LATENCY_SIM 2 points, 8 shots, len_err 0, overflow 0, "
                                "largest 100 cycles = 800.0 ns (phen d7_r7 p=0.01)")


def test_res_bin_disagreeing_with_json_fails(tmp_path):
    mk(tmp_path, [("cc", 3, 1, 0.01, [9, 10])], res=lambda c: [c[0], c[1] + 1])
    r = run(tmp_path)
    assert r.returncode == 1 and "header CYCLES differ" in r.stderr


def test_missing_clock_line_fails(tmp_path):
    mk(tmp_path, [("cc", 3, 1, 0.01, [9])])
    (tmp_path / "docs" / "build_summary_d3_r1.txt").write_text("no clock here\n")
    r = run(tmp_path)
    assert r.returncode == 1 and "no pl_clk0 line" in r.stderr
