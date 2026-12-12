// Fase 3: reconstrói sinais de teste sem rede e mede o tempo.
// Uso: reconstruir <modelo> <cgnr|cgne> <ganho 0|1> <saida_dir> <sinal> [<sinal> ...]
// Imprime uma linha JSON por sinal e grava f em <saida_dir>/<sinal>_<alg>[_ganho].cpp.f64
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>

#include "reconstrucao.hpp"

using namespace reconstrucao;
using relogio = std::chrono::steady_clock;

static double ms_desde(relogio::time_point t) {
    return std::chrono::duration<double, std::milli>(relogio::now() - t).count();
}

int main(int argc, char** argv) {
    if (argc < 6) {
        std::fprintf(stderr, "uso: %s <modelo> <cgnr|cgne> <ganho 0|1> <saida_dir> <sinal>...\n", argv[0]);
        return 1;
    }
    int numero = std::atoi(argv[1]);
    std::string alg = argv[2];
    bool ganho = std::string(argv[3]) == "1";
    std::string saida = argv[4];
    auto algoritmo = alg == "cgne" ? cgne : cgnr;

    auto t = relogio::now();
    Modelo m = carregar_modelo(numero);
    std::printf("{\"carga_modelo_ms\": %.1f, \"memoria_H_MiB\": %.1f}\n", ms_desde(t),
                (m.H.bytes() + m.Ht.bytes()) / 1048576.0);

    for (int i = 5; i < argc; ++i) {
        std::string sinal = argv[i];
        std::vector<double> g = carregar_sinal(sinal);
        if (ganho) aplicar_ganho(g, m.S);
        t = relogio::now();
        Resultado r = algoritmo(m, g, TOLERANCIA, MAX_ITERACOES);
        double dt = ms_desde(t);
        std::printf("{\"sinal\": \"%s\", \"algoritmo\": \"%s\", \"ganho\": %s, \"iteracoes\": %d, "
                    "\"tempo_ms\": %.2f, \"erro_final\": %.3e}\n",
                    sinal.c_str(), alg.c_str(), ganho ? "true" : "false", r.iteracoes, dt, r.erros.back());
        std::ofstream out(saida + "/" + sinal + "_" + alg + (ganho ? "_ganho" : "") + ".cpp.f64", std::ios::binary);
        out.write(reinterpret_cast<const char*>(r.f.data()), r.f.size() * sizeof(double));
    }
}
