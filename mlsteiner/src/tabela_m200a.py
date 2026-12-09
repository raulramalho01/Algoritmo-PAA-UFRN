#!/usr/bin/env python3
"""Tabela por instância do experimento principal (classe m200a, 10 instâncias x
10 sementes da VNS e da VNS sem troca). Lê resultados_meta/benchmark_meta.csv e
grava resultados_meta/tabela_m200a.tex, que define \\TabelaMdoisA e os números
usados no texto (\\MdoisAEstatisticas).

Uso: python3 tabela_m200a.py
"""
import csv
import os
import statistics as st
from collections import defaultdict
from itertools import product

CLASSE = "m200a"
PASTA = "resultados_meta"


def br(x, casas=2):
    return f"{x:.{casas}f}".replace(".", ",")


def wilcoxon_exato(dif):
    """Wilcoxon pareado, bicaudal, distribuição exata (sem empates nem zeros)."""
    d = [x for x in dif if x != 0]
    ordem = sorted(range(len(d)), key=lambda i: abs(d[i]))
    rank = {i: r + 1 for r, i in enumerate(ordem)}
    w_menos = sum(rank[i] for i in range(len(d)) if d[i] < 0)
    w_mais = sum(rank[i] for i in range(len(d)) if d[i] > 0)
    w = min(w_menos, w_mais)
    n = len(d)
    cont = sum(1 for sinais in product((0, 1), repeat=n)
               if sum(i + 1 for i in range(n) if sinais[i]) <= w)
    return w, min(1.0, 2 * cont / 2 ** n)


def main():
    with open(os.path.join(PASTA, "benchmark_meta.csv"), newline="") as f:
        linhas = [r for r in csv.DictReader(f) if r["classe"] == CLASSE and r["status"] == "ok"]
    por = defaultdict(list)
    for r in linhas:
        por[(int(r["instancia"]), r["algoritmo"])].append(r)
    insts = sorted({i for (i, a) in por if a == "exato"})

    corpo, med_v, med_s, it_v, it_s, tv_all, ts_all = [], [], [], [], [], [], []
    acertos = {"vns": 0, "vns_st": 0}
    total = {"vns": 0, "vns_st": 0}
    for i in insts:
        g = lambda a: por[(i, a)]  # noqa: E731
        ref = min(int(r["rotulos"]) for a in ("cerulli", "mvca", "pilot", "vns", "vns_st", "exato")
                  for r in g(a))
        ex = g("exato")[0]
        prov = ex["otimo_provado"] == "1"
        cel = []
        for a in ("vns", "vns_st"):
            rs = g(a)
            t = [float(r["t_melhor"]) for r in rs]
            ac = sum(int(r["rotulos"]) == ref for r in rs)
            acertos[a] += ac
            total[a] += len(rs)
            (med_v if a == "vns" else med_s).append(st.mean(t))
            (tv_all if a == "vns" else ts_all).extend(t)
            (it_v if a == "vns" else it_s).extend(int(r["iteracoes"]) for r in rs)
            cel.append(f"{ac}/{len(rs)} & {br(st.mean(t))} $\\pm$ {br(st.stdev(t))}")
        corpo.append(
            f"{i} & {ref}{'' if prov else '$^\\dagger$'} & {g('cerulli')[0]['rotulos']} & "
            f"{g('mvca')[0]['rotulos']} & {g('pilot')[0]['rotulos']} & "
            f"{br(float(g('pilot')[0]['tempo_s']), 1)} & {ex['rotulos']} & "
            f"{br(float(ex['tempo_s']), 0)} & {cel[0]} & {cel[1]} \\\\")

    dif = [a - b for a, b in zip(med_v, med_s)]
    w, p = wilcoxon_exato(dif)
    mais_rapida = sum(x > 0 for x in dif)
    nprov = sum(por[(i, "exato")][0]["otimo_provado"] == "1" for i in insts)

    out = ["% gerado por tabela_m200a.py -- não editar à mão",
           "\\newcommand{\\TabelaMdoisA}{%",
           "\\begin{tabular}{rrrrrrrrrrrr}", "\\toprule",
           " & & & & \\multicolumn{2}{c}{Pilot} & \\multicolumn{2}{c}{Exato} & "
           "\\multicolumn{2}{c}{VNS} & \\multicolumn{2}{c}{VNS s/troca} \\\\",
           "\\cmidrule(lr){5-6}\\cmidrule(lr){7-8}\\cmidrule(lr){9-10}\\cmidrule(lr){11-12}",
           "Inst. & ref & Cer. & MVCA-S & cores & $t$ (s) & cores & $t$ (s) & "
           "acertos & $t^*$ (s) & acertos & $t^*$ (s) \\\\ \\midrule", *corpo, "\\midrule",
           f"Total & & & & & & & & {acertos['vns']}/{total['vns']} & "
           f"{br(st.mean(tv_all))} $\\pm$ {br(st.stdev(tv_all))} & "
           f"{acertos['vns_st']}/{total['vns_st']} & "
           f"{br(st.mean(ts_all))} $\\pm$ {br(st.stdev(ts_all))} \\\\",
           "\\bottomrule", "\\end{tabular}}", "",
           f"\\newcommand{{\\MdoisAInst}}{{{len(insts)}}}",
           f"\\newcommand{{\\MdoisAProvados}}{{{nprov}}}",
           f"\\newcommand{{\\MdoisAAcertosVNS}}{{{acertos['vns']}/{total['vns']}}}",
           f"\\newcommand{{\\MdoisAAcertosST}}{{{acertos['vns_st']}/{total['vns_st']}}}",
           f"\\newcommand{{\\MdoisAItVNS}}{{{st.mean(it_v):.0f}}}",
           f"\\newcommand{{\\MdoisAItST}}{{{st.mean(it_s):.0f}}}",
           f"\\newcommand{{\\MdoisAMedianaVNS}}{{{br(st.median(tv_all))}}}",
           f"\\newcommand{{\\MdoisAMedianaST}}{{{br(st.median(ts_all))}}}",
           f"\\newcommand{{\\MdoisAWilcoxonW}}{{{w}}}",
           f"\\newcommand{{\\MdoisAWilcoxonP}}{{{br(p, 3)}}}",
           f"\\newcommand{{\\MdoisAMaisRapida}}{{{mais_rapida}}}"]
    caminho = os.path.join(PASTA, "tabela_m200a.tex")
    with open(caminho, "w") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out))
    print(f"\nWilcoxon W={w} p={p:.4f}; VNS s/troca mais rápida em {mais_rapida}/{len(dif)}")


if __name__ == "__main__":
    main()
