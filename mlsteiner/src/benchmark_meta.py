#!/usr/bin/env python3
"""
Bateria de testes do trabalho 03 (meta-heurística VNS), feita para rodar por
cerca de 20 horas. Usa a mesma infraestrutura de benchmark.py (processo
separado por execução, limite duro, CSV retomável).

Algoritmos:
    cerulli   guloso de Cerulli et al. (2006)
    mvca      MVCA-Steiner
    pilot     Pilot Method
    exato     branch-and-bound (limite --limite segundos)
    vns       VNS com busca local completa (eliminação + troca 2-por-1),
              --sementes execuções independentes por instância
    vns_st    VNS sem a troca 2-por-1 (só eliminação), 1 execução: ablação

Classes (d = 0.2 e q = 0.4 n), tamanhos intermediários: maiores que a
"pequena" do trabalho 02 e menores que a "grande" (n = 300, l = 300):
    media    n=150 l=75    (mesmas instâncias do trabalho 02; exato ~45 s)
    m200a    n=200 l=100
    m200b    n=200 l=200
    m250     n=250 l=125

A ordem de execução intercala as classes (instância 0 de todas, depois a 1,
...), então, se a bateria for interrompida, todas as classes têm dados.
Rodar o mesmo comando de novo continua de onde parou.

Uso:
    python3 benchmark_meta.py                         # padrão (~20 h)
    python3 benchmark_meta.py --instancias 2 --limite 60 --tempo-vns 5   # teste rápido
    python3 benchmark_meta.py --so-resumo             # só refaz resumo e tabelas

Saídas (pasta resultados_meta/):
    benchmark_meta.csv   uma linha por (instância, algoritmo, semente)
    resumo_meta.txt      médias por classe e algoritmo
    tabelas_meta.tex     tabelas prontas para o artigo (\\input)
"""
import argparse
import csv
import multiprocessing as mp
import os
import platform
import time
from collections import defaultdict
from datetime import datetime, timedelta

from exato import exato_com_estatisticas
from gerador import gerar, ler, salvar, semente
from guloso import (arestas_por_rotulo, extrair_arvore, guloso_cerulli,
                    verificar_arvore)
from heuristica import mvca_steiner
from pilot import pilot
from vns import vns_com_estatisticas

CLASSES = {
    #  nome     n    l    d    q
    "media": (150, 75, 0.2, 60),
    "m200a": (200, 100, 0.2, 80),
    "m200b": (200, 200, 0.2, 80),
    "m250":  (250, 125, 0.2, 100),
}
ALGORITMOS = ["cerulli", "mvca", "pilot", "vns", "vns_st", "exato"]
PASTA_INST = "instancias_benchmark"
CAMPOS = ["classe", "instancia", "n", "l", "d", "q", "m", "algoritmo", "semente",
          "status", "rotulos", "tempo_s", "t_melhor", "iteracoes", "inicial",
          "otimo_provado", "nos_bb", "arvore_ok", "solucao", "data_hora"]


def executar(alg, sem, caminho, a, fila):
    try:
        n, l, arestas, basicos = ler(caminho)
        extra = {}
        t = time.perf_counter()
        if alg == "cerulli":
            C = guloso_cerulli(n, l, arestas, basicos)
        elif alg == "mvca":
            C = mvca_steiner(n, l, arestas, basicos)
        elif alg == "pilot":
            C = pilot(n, l, arestas, basicos)
        elif alg in ("vns", "vns_st"):
            C, info = vns_com_estatisticas(n, l, arestas, basicos, tempo=a.tempo_vns,
                                           semente=sem, troca=(alg == "vns"))
            extra = {"t_melhor": f"{info['t_melhor']:.4f}", "iteracoes": info["iteracoes"],
                     "inicial": info["inicial"]}
        elif alg == "exato":
            C, info = exato_com_estatisticas(n, l, arestas, basicos, limite=a.limite)
            extra = {"otimo_provado": int(info["otimo"]), "nos_bb": info["nos"],
                     "inicial": info["inicial"]}
        else:
            raise ValueError(alg)
        dt = time.perf_counter() - t
        T = extrair_arvore(n, arestas_por_rotulo(l, arestas), basicos, C)
        try:
            verificar_arvore(n, arestas, basicos, T)
            ok = 1
        except AssertionError:
            ok = 0
        fila.put({"status": "ok", "rotulos": len(C), "tempo_s": f"{dt:.4f}", "arvore_ok": ok,
                  "solucao": " ".join(map(str, sorted(C))), **extra})
    except Exception as e:  # noqa: BLE001
        fila.put({"status": f"erro: {type(e).__name__}: {e}"})


def rodar(alg, sem, caminho, a):
    fila = mp.Queue()
    p = mp.Process(target=executar, args=(alg, sem, caminho, a, fila))
    inicio = time.perf_counter()
    p.start()
    try:
        res = fila.get(timeout=a.limite_duro)
    except Exception:
        res = {"status": "timeout", "tempo_s": f"{time.perf_counter() - inicio:.4f}"}
    p.join(5)
    if p.is_alive():
        p.terminate()
        p.join()
    return res


def preparar_instancia(classe, r):
    n, l, d, q = CLASSES[classe]
    os.makedirs(PASTA_INST, exist_ok=True)
    caminho = os.path.join(PASTA_INST, f"{classe}_n{n}_l{l}_d{int(d * 10)}_q{q}_{r}.txt")
    if not os.path.exists(caminho):
        salvar(caminho, *gerar(n, l, d, q, semente(n, l, d, q, r)))
    return caminho


# ---------------------------------------------------------------------------
# Resumo e tabelas LaTeX
# ---------------------------------------------------------------------------
def media(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def num(x, casas=2):
    if x != x:  # nan
        return "--"
    return f"{x:.{casas}f}".replace(".", ",")


def carregar(csv_path):
    with open(csv_path, newline="") as f:
        return [r for r in csv.DictReader(f) if r["status"] == "ok"]


def resumo(csv_path, pasta):
    linhas = carregar(csv_path)
    por = defaultdict(list)                       # (classe, inst, alg) -> linhas
    for r in linhas:
        por[(r["classe"], r["instancia"], r["algoritmo"])].append(r)
    instancias = defaultdict(set)
    for (c, i, _a) in por:
        instancias[c].add(i)

    # referência: melhor valor conhecido (BKS) e se é ótimo provado
    ref, provado = {}, {}
    for c in instancias:
        for i in instancias[c]:
            vals = [int(r["rotulos"]) for a in ALGORITMOS for r in por.get((c, i, a), [])]
            if vals:
                ref[(c, i)] = min(vals)
            ex = por.get((c, i, "exato"), [])
            provado[(c, i)] = bool(ex) and ex[0]["otimo_provado"] == "1"

    nomes = {"cerulli": "Cer.", "mvca": "MVCA-S", "pilot": "Pilot", "vns": "VNS",
             "vns_st": "VNS s/troca", "exato": "Exato"}
    txt = [f"Resumo gerado em {datetime.now():%Y-%m-%d %H:%M:%S}",
           "ref = melhor valor conhecido (mínimo entre todos os algoritmos e sementes)",
           "vns: 'rot' = média de todas as execuções; 'melhor' = melhor semente por instância", ""]
    tab_q, tab_t, tab_v = [], [], []
    for c, (n, l, d, q) in CLASSES.items():
        insts = sorted(i for i in instancias.get(c, ()) if (c, i) in ref)
        # só instâncias completas (todos os algoritmos rodaram), para comparar o mesmo conjunto
        insts = [i for i in insts if all(por.get((c, i, a)) for a in ALGORITMOS)]
        if not insts:
            continue
        nprov = sum(provado[(c, i)] for i in insts)
        txt.append(f"--- {c}: n={n} l={l} q={q}  instâncias completas={len(insts)}  "
                   f"ótimo provado em {nprov}")
        linha_rot, linha_eq, linha_gap, linha_t = [], [], [], []
        for a in ALGORITMOS:
            rot, eq, gap, ts, tm = [], 0, [], [], []
            for i in insts:
                rs = por[(c, i, a)]
                vals = [int(r["rotulos"]) for r in rs]
                rot.extend(vals)
                eq += sum(v == ref[(c, i)] for v in vals) / len(vals)
                gap.extend(v - ref[(c, i)] for v in vals)
                ts.extend(float(r["tempo_s"]) for r in rs)
                tm.extend(float(r["t_melhor"]) for r in rs if r.get("t_melhor"))
            txt.append(f"{c:<6} {a:<8} rot={media(rot):5.2f} =ref={eq:5.1f} gap={media(gap):5.2f} "
                       f"t_méd={media(ts):9.3f} t_máx={max(ts):9.3f}"
                       + (f" t_melhor={media(tm):7.3f}" if tm else ""))
            linha_rot.append(num(media(rot)))
            linha_eq.append(num(eq, 1).replace(",0", ""))
            linha_gap.append(num(media(gap)))
            linha_t.append((num(media(ts), 3 if media(ts) < 10 else 1),
                            num(max(ts), 3 if max(ts) < 10 else 1)))
        # VNS: melhor das sementes e tempo até a melhor
        vb = [min(int(r["rotulos"]) for r in por[(c, i, "vns")]) for i in insts]
        vb_eq = sum(v == ref[(c, i)] for v, i in zip(vb, insts))
        tm = [float(r["t_melhor"]) for i in insts for r in por[(c, i, "vns")]]
        robusto = sum(len({r["rotulos"] for r in por[(c, i, "vns")]}) == 1 for i in insts)
        txt.append(f"{c:<6} vns(melhor semente) rot={media(vb):5.2f} =ref={vb_eq}  "
                   f"t_melhor méd={media(tm):.3f} máx={max(tm):.3f}  "
                   f"instâncias com todas as sementes iguais={robusto}")
        rotulo = f"{c} \\\\ $n={n}$, $\\ell={l}$"
        dag = "" if nprov == len(insts) else "$^\\dagger$"
        tab_q.append(f"\\multirow{{3}}{{*}}{{\\shortstack[l]{{{c}{dag} ({len(insts)}) \\\\ "
                     f"$n={n}$, $\\ell={l}$}}}}\n"
                     f"  & cores & {' & '.join(linha_rot)} \\\\\n"
                     f"  & =ref  & {' & '.join(linha_eq)} \\\\\n"
                     f"  & gap   & {' & '.join(linha_gap)} \\\\ \\midrule")
        tab_t.append(f"{c} & " + " & ".join(f"{m} & {x}" for m, x in linha_t) + " \\\\")
        tab_v.append(f"{c} & {len(insts)} & {nprov} & {num(media(vb))} & {vb_eq} & "
                     f"{robusto} & {num(media(tm), 2)} & {num(max(tm), 2)} \\\\")
        _ = rotulo
    txt_s = "\n".join(txt) + "\n"
    with open(os.path.join(pasta, "resumo_meta.txt"), "w") as f:
        f.write(txt_s)
    cab = " & ".join(nomes[a] for a in ALGORITMOS)
    with open(os.path.join(pasta, "tabelas_meta.tex"), "w") as f:
        f.write("% gerado por benchmark_meta.py -- não editar à mão\n")
        f.write("\\newcommand{\\TabelaQualidade}{%\n\\begin{tabular}{llrrrrrr}\n\\toprule\n"
                f"Classe & & {cab} \\\\ \\midrule\n" + "\n".join(tab_q).removesuffix(" \\midrule")
                + "\n\\bottomrule\n\\end{tabular}}\n\n")
        f.write("\\newcommand{\\TabelaTempo}{%\n\\begin{tabular}{l" + "rr" * len(ALGORITMOS)
                + "}\n\\toprule\n & " + " & ".join(f"\\multicolumn{{2}}{{c}}{{{nomes[a]}}}"
                                                     for a in ALGORITMOS)
                + " \\\\\nClasse & " + " & ".join(["méd. & máx."] * len(ALGORITMOS))
                + " \\\\ \\midrule\n" + "\n".join(tab_t) + "\n\\bottomrule\n\\end{tabular}}\n\n")
        f.write("\\newcommand{\\TabelaVNS}{%\n\\begin{tabular}{lrrrrrrr}\n\\toprule\n"
                "Classe & inst. & prov. & melhor & =ref & estável & $t^*$ méd. & $t^*$ máx. "
                "\\\\ \\midrule\n" + "\n".join(tab_v) + "\n\\bottomrule\n\\end{tabular}}\n")
    return txt_s


def main():
    ap = argparse.ArgumentParser(description="Bateria do trabalho 03 (VNS)")
    ap.add_argument("--instancias", type=int, default=15, help="instâncias por classe (15)")
    ap.add_argument("--limite", type=float, default=900.0, help="limite do exato em s (900)")
    ap.add_argument("--tempo-vns", type=float, default=60.0, help="tempo de cada VNS em s (60)")
    ap.add_argument("--sementes", type=int, default=5, help="execuções da VNS por instância (5)")
    ap.add_argument("--limite-duro", type=float, default=3600.0)
    ap.add_argument("--classes", nargs="+", choices=list(CLASSES), default=list(CLASSES))
    ap.add_argument("--saida", default="resultados_meta")
    ap.add_argument("--so-resumo", action="store_true")
    a = ap.parse_args()

    os.makedirs(a.saida, exist_ok=True)
    csv_path = os.path.join(a.saida, "benchmark_meta.csv")
    if a.so_resumo:
        print(resumo(csv_path, a.saida))
        return

    feitos = set()
    if os.path.exists(csv_path):
        with open(csv_path, newline="") as f:
            feitos = {(r["classe"], r["instancia"], r["algoritmo"], r["semente"])
                      for r in csv.DictReader(f)}
    novo = not os.path.exists(csv_path)
    tarefas = []
    for r in range(a.instancias):
        for c in a.classes:
            for alg in ALGORITMOS:
                for s in (range(a.sementes) if alg in ("vns", "vns_st") else [0]):
                    tarefas.append((c, r, alg, s))
    pend = [t for t in tarefas if (t[0], str(t[1]), t[2], str(t[3])) not in feitos]

    print(f"Início: {datetime.now():%Y-%m-%d %H:%M:%S} | {platform.node()} | "
          f"Python {platform.python_version()}")
    print(f"Classes {a.classes} | {a.instancias} inst/classe | exato {a.limite:.0f} s | "
          f"VNS {a.tempo_vns:.0f} s x {a.sementes} sementes")
    print(f"Tarefas: {len(tarefas)} ({len(tarefas) - len(pend)} feitas, {len(pend)} pendentes)",
          flush=True)

    inicio = time.time()
    with open(csv_path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        if novo:
            w.writeheader()
        for k, (c, r, alg, s) in enumerate(pend, 1):
            n, l, d, q = CLASSES[c]
            caminho = preparar_instancia(c, r)
            with open(caminho) as fi:
                m = int(fi.readline().split()[1])
            res = rodar(alg, s, caminho, a)
            w.writerow({"classe": c, "instancia": r, "n": n, "l": l, "d": d, "q": q, "m": m,
                        "algoritmo": alg, "semente": s,
                        "data_hora": f"{datetime.now():%Y-%m-%d %H:%M:%S}", **res})
            f.flush()
            extra = ""
            if alg == "exato" and res.get("status") == "ok":
                extra = " ótimo" if res.get("otimo_provado") else " SEM PROVA"
            if alg.startswith("vns") and res.get("status") == "ok":
                extra = f" (melhor em {float(res['t_melhor']):.2f}s)"
            print(f"[{k:>4}/{len(pend)}] {c:<6} #{r:<2} {alg:<7} s{s} {res.get('status', ''):<6} "
                  f"rót={res.get('rotulos', '-'):>3} t={float(res.get('tempo_s', 0)):8.2f}s{extra}"
                  f"  ({timedelta(seconds=int(time.time() - inicio))})", flush=True)
            if alg == "exato":                    # atualiza o resumo a cada instância completa
                try:
                    resumo(csv_path, a.saida)
                except Exception:  # noqa: BLE001
                    pass

    print()
    print(resumo(csv_path, a.saida))
    print(f"Fim: {datetime.now():%Y-%m-%d %H:%M:%S} | duração "
          f"{timedelta(seconds=int(time.time() - inicio))}")


if __name__ == "__main__":
    main()
