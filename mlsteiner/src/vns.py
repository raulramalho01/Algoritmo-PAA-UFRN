#!/usr/bin/env python3
"""
Meta-heurística VNS (Variable Neighbourhood Search) para o MLSteiner
(coluna "VNS" das tabelas do trabalho 03).

Inspirada na VNS de Consoli et al. (2009), que foi o melhor método do artigo
deles. A solução é um conjunto viável de rótulos C.

  * Solução inicial: MVCA-Steiner (heuristica.py) seguida de busca local.
  * Agitação (shaking) na vizinhança k: tira k rótulos sorteados da melhor
    solução e completa de novo com uma gulosa aleatorizada (escolhe ao acaso
    entre os rótulos que deixam o menor nº de componentes de Steiner), sem
    deixar que os k rótulos retirados voltem logo de cara.
  * Busca local: (1) remove rótulos redundantes em ordem aleatória;
    (2) troca 2-por-1: tenta tirar dois rótulos a, b e pôr um só rótulo c
    que mantenha os básicos conectados. Repete enquanto melhorar.
  * Mudança de vizinhança: se melhorou, volta a k = 1; senão, k = k + 1.
    Quando k passa de kmax = |C*|, recomeça em k = 1 (nova rodada).
  * Parada: limite de tempo e/ou nº máximo de rodadas sem melhora.

Uso:
    python3 vns.py instancia.txt                  # 10 s, semente 0
    python3 vns.py instancia.txt --tempo 60 --semente 3
    python3 vns.py instancia.txt --sem-troca      # busca local só com eliminação
"""
import random
import sys
import time

from guloso import (UnionFind, arestas_por_rotulo, avaliar_rotulo,
                    resolver_e_mostrar, viavel)
from heuristica import mvca_steiner


# ---------------------------------------------------------------------------
# Peças básicas
# ---------------------------------------------------------------------------
def _uf_de(n, por_rotulo, basicos, C):
    """Union-find de G[C] e o vetor 'tem_basico' indexado pela raiz."""
    uf = UnionFind(n)
    for c in C:
        for (u, v) in por_rotulo[c]:
            uf.unir(u, v)
    tem_basico = [False] * n
    for b in basicos:
        tem_basico[uf.achar(b)] = True
    return uf, tem_basico


def completar_aleatorio(n, l, por_rotulo, basicos, parcial, proibidos, rng):
    """Gulosa aleatorizada: parte de 'parcial' e adiciona, a cada passo, um rótulo
    sorteado entre os que deixam o MENOR nº de componentes de Steiner.
    Rótulos em 'proibidos' só são usados se não houver outra saída."""
    C = list(parcial)
    uf, tem_basico = _uf_de(n, por_rotulo, basicos, C)
    usados = set(C)
    raizes = {uf.achar(b) for b in basicos}
    while len(raizes) > 1:
        melhores, melhor_s = [], None
        for fase in (0, 1):                        # fase 1 libera os proibidos
            for c in range(l):
                if c in usados or not por_rotulo[c] or ((c in proibidos) != fase):
                    continue
                s, a, u = avaliar_rotulo(uf, por_rotulo[c], tem_basico, raizes)
                if u == 0:
                    continue
                if melhor_s is None or s < melhor_s:
                    melhores, melhor_s = [c], s
                elif s == melhor_s:
                    melhores.append(c)
            if melhores and (melhor_s < len(raizes) or fase == 1):
                break                              # só libera proibidos se nada reduzir
        if not melhores:
            raise ValueError("os vértices básicos não podem ser conectados")
        c = rng.choice(melhores)
        C.append(c)
        usados.add(c)
        for (u, v) in por_rotulo[c]:
            a, b = uf.achar(u), uf.achar(v)
            if a != b:
                tb = tem_basico[a] or tem_basico[b]
                uf.unir(a, b)
                tem_basico[uf.achar(a)] = tb
        raizes = {uf.achar(b) for b in basicos}
    return C


def eliminar_aleatorio(n, por_rotulo, basicos, C, rng):
    C = list(C)
    ordem = C[:]
    rng.shuffle(ordem)
    for c in ordem:
        sem_c = [x for x in C if x != c]
        if viavel(n, por_rotulo, basicos, sem_c):
            C = sem_c
    return C


def troca_2_por_1(n, l, por_rotulo, basicos, C, rng):
    """Procura a, b em C e c fora de C tais que C - {a, b} + {c} é viável.
    Devolve a nova solução (com um rótulo a menos) ou None."""
    pares = [(i, j) for i in range(len(C)) for j in range(i + 1, len(C))]
    rng.shuffle(pares)
    fora = [c for c in range(l) if c not in set(C) and por_rotulo[c]]
    for (i, j) in pares:
        resto = [x for k, x in enumerate(C) if k != i and k != j]
        uf, tem_basico = _uf_de(n, por_rotulo, basicos, resto)
        raizes = {uf.achar(b) for b in basicos}
        if len(raizes) == 1:                      # nem precisa de c
            return resto
        rng.shuffle(fora)
        for c in fora:
            s, _, _ = avaliar_rotulo(uf, por_rotulo[c], tem_basico, raizes)
            if s == 1:
                return resto + [c]
    return None


def busca_local(n, l, por_rotulo, basicos, C, rng, troca=True):
    C = eliminar_aleatorio(n, por_rotulo, basicos, C, rng)
    while troca and len(C) >= 2:
        novo = troca_2_por_1(n, l, por_rotulo, basicos, C, rng)
        if novo is None:
            break
        C = eliminar_aleatorio(n, por_rotulo, basicos, novo, rng)
    return C


# ---------------------------------------------------------------------------
# VNS
# ---------------------------------------------------------------------------
def vns_com_estatisticas(n, l, arestas, basicos, tempo=10.0, semente=0,
                         rodadas_sem_melhora=None, troca=True):
    """Devolve (C, info). info = {"inicial": |MVCA-S|, "iteracoes", "t_melhor",
    "historico": [(tempo, tamanho), ...] a cada melhora}."""
    inicio = time.perf_counter()
    rng = random.Random(semente)
    por_rotulo = arestas_por_rotulo(l, arestas)
    basicos = list(set(basicos))
    info = {"inicial": 0, "iteracoes": 0, "t_melhor": 0.0, "historico": []}
    if len(basicos) <= 1:
        return [], info

    C0 = mvca_steiner(n, l, arestas, basicos)
    info["inicial"] = len(C0)
    melhor = busca_local(n, l, por_rotulo, basicos, C0, rng, troca)
    info["t_melhor"] = time.perf_counter() - inicio
    info["historico"].append((round(info["t_melhor"], 3), len(melhor)))

    sem_melhora = 0
    while len(melhor) > 1:
        if tempo is not None and time.perf_counter() - inicio > tempo:
            break
        if rodadas_sem_melhora is not None and sem_melhora >= rodadas_sem_melhora:
            break
        k, melhorou_na_rodada = 1, False
        while k <= len(melhor):
            if tempo is not None and time.perf_counter() - inicio > tempo:
                break
            info["iteracoes"] += 1
            retirados = rng.sample(melhor, k)
            parcial = [c for c in melhor if c not in retirados]
            C = completar_aleatorio(n, l, por_rotulo, basicos, parcial, set(retirados), rng)
            C = busca_local(n, l, por_rotulo, basicos, C, rng, troca)
            if len(C) < len(melhor):
                melhor, k, melhorou_na_rodada = C, 1, True
                info["t_melhor"] = time.perf_counter() - inicio
                info["historico"].append((round(info["t_melhor"], 3), len(melhor)))
            else:
                if len(C) == len(melhor):         # aceita solução de mesmo tamanho:
                    melhor = C                    # ajuda a sair de platôs
                k += 1
        sem_melhora = 0 if melhorou_na_rodada else sem_melhora + 1
    return melhor, info


def vns(n, l, arestas, basicos, tempo=10.0, semente=0, troca=True):
    return vns_com_estatisticas(n, l, arestas, basicos, tempo, semente, troca=troca)[0]


if __name__ == "__main__":
    args = sys.argv[1:]

    def opcao(nome, padrao, tipo):
        if nome in args:
            i = args.index(nome)
            v = tipo(args[i + 1])
            del args[i:i + 2]
            return v
        return padrao

    tempo = opcao("--tempo", 10.0, float)
    sem = opcao("--semente", 0, int)
    troca = "--sem-troca" not in args
    args = [a for a in args if a != "--sem-troca"]
    if len(args) != 1:
        sys.exit("uso: python3 vns.py instancia.txt [--tempo S] [--semente K] [--sem-troca]")
    info = {}

    def resolver(*a):
        C, i = vns_com_estatisticas(*a, tempo=tempo, semente=sem, troca=troca)
        info.update(i)
        return C

    resolver_e_mostrar("VNS", resolver, args[0])
    print(f"inicial (MVCA-S): {info['inicial']}, iterações: {info['iteracoes']}, "
          f"melhor achada em {info['t_melhor']:.2f} s, histórico: {info['historico']}")
