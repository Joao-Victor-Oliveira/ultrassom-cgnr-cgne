// Núcleo de reconstrução de imagens: modelos (H em CSR), ganho de sinal, CGNR e CGNE.
// Equivalente a python/reconstrucao.py; sem rede, usado pelo servidor C++ e pelos testes da fase 3.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace reconstrucao {

constexpr double TOLERANCIA = 1e-4;
constexpr int MAX_ITERACOES = 10;

// Matriz esparsa no formato gerado por ferramentas/gerar_csr.py
struct MatrizCSR {
    int64_t linhas = 0, colunas = 0;
    std::vector<int64_t> indptr;
    std::vector<int32_t> indices;
    std::vector<double> valores;

    // y = A·x, paralelizado por linha com OpenMP
    void multiplicar(const std::vector<double>& x, std::vector<double>& y) const;
    size_t bytes() const;
};

MatrizCSR ler_csr(const std::string& caminho);

struct Modelo {
    int numero = 0;
    MatrizCSR H, Ht;  // Hᵀ guardada explicitamente: Hᵀ·r em CSR é muito mais rápido que via H
    int S = 0;        // amostras por sensor
    int lado = 0;     // imagem lado×lado
};

Modelo carregar_modelo(int numero);
std::vector<double> carregar_sinal(const std::string& nome);

// γ_l = 100 + l·√l / 20, l = 1..S, aplicado a cada sensor (g agrupado por sensor: g[c·S + l])
void aplicar_ganho(std::vector<double>& g, int S);

struct Resultado {
    std::vector<double> f;
    int iteracoes = 0;
    std::vector<double> erros;
};

Resultado cgnr(const Modelo& m, const std::vector<double>& g,
               double tol = TOLERANCIA, int max_it = MAX_ITERACOES);
Resultado cgne(const Modelo& m, const std::vector<double>& g,
               double tol = TOLERANCIA, int max_it = MAX_ITERACOES);

std::string diretorio_bin();

}  // namespace reconstrucao
