#include "reconstrucao.hpp"

#include <cblas.h>

#include <cmath>
#include <fstream>
#include <stdexcept>

namespace reconstrucao {

std::string diretorio_bin() { return std::string(DADOS_DIR) + "/bin/"; }

void MatrizCSR::multiplicar(const std::vector<double>& x, std::vector<double>& y) const {
    y.resize(linhas);
#pragma omp parallel for schedule(static)
    for (int64_t i = 0; i < linhas; ++i) {
        double soma = 0.0;
        for (int64_t k = indptr[i]; k < indptr[i + 1]; ++k) soma += valores[k] * x[indices[k]];
        y[i] = soma;
    }
}

size_t MatrizCSR::bytes() const {
    return indptr.size() * sizeof(int64_t) + indices.size() * sizeof(int32_t) + valores.size() * sizeof(double);
}

template <typename T>
static void ler_vetor(std::ifstream& in, std::vector<T>& v, int64_t n) {
    v.resize(n);
    in.read(reinterpret_cast<char*>(v.data()), n * sizeof(T));
}

MatrizCSR ler_csr(const std::string& caminho) {
    std::ifstream in(caminho, std::ios::binary);
    if (!in) throw std::runtime_error("não foi possível abrir " + caminho);
    MatrizCSR m;
    int64_t cab[3];
    in.read(reinterpret_cast<char*>(cab), sizeof(cab));
    m.linhas = cab[0];
    m.colunas = cab[1];
    ler_vetor(in, m.indptr, m.linhas + 1);
    ler_vetor(in, m.indices, cab[2]);
    ler_vetor(in, m.valores, cab[2]);
    if (!in) throw std::runtime_error("arquivo CSR truncado: " + caminho);
    return m;
}

Modelo carregar_modelo(int numero) {
    Modelo m;
    m.numero = numero;
    std::string nome;
    if (numero == 1) {
        nome = "H-1", m.S = 794, m.lado = 60;
    } else if (numero == 2) {
        nome = "H-2", m.S = 436, m.lado = 30;
    } else {
        throw std::invalid_argument("modelo inexistente: " + std::to_string(numero));
    }
    m.H = ler_csr(diretorio_bin() + nome + ".csr");
    m.Ht = ler_csr(diretorio_bin() + nome + "T.csr");
    return m;
}

std::vector<double> carregar_sinal(const std::string& nome) {
    std::ifstream in(diretorio_bin() + nome + ".f64", std::ios::binary | std::ios::ate);
    if (!in) throw std::runtime_error("sinal inexistente: " + nome);
    std::vector<double> g(in.tellg() / sizeof(double));
    in.seekg(0);
    in.read(reinterpret_cast<char*>(g.data()), g.size() * sizeof(double));
    return g;
}

void aplicar_ganho(std::vector<double>& g, int S) {
    for (size_t c = 0; c < g.size() / S; ++c)
        for (int l = 1; l <= S; ++l) g[c * S + l - 1] *= 100.0 + (1.0 / 20.0) * l * std::sqrt(static_cast<double>(l));
}

static double dot(const std::vector<double>& a, const std::vector<double>& b) {
    return cblas_ddot(static_cast<int>(a.size()), a.data(), 1, b.data(), 1);
}

// y += alfa·x
static void axpy(double alfa, const std::vector<double>& x, std::vector<double>& y) {
    cblas_daxpy(static_cast<int>(x.size()), alfa, x.data(), 1, y.data(), 1);
}

Resultado cgnr(const Modelo& m, const std::vector<double>& g, double tol, int max_it) {
    Resultado res;
    res.f.assign(m.H.colunas, 0.0);
    std::vector<double> r = g;  // r0 = g - H·f0, com f0 = 0
    std::vector<double> z, w;
    m.Ht.multiplicar(r, z);
    std::vector<double> p = z;
    double zz = dot(z, z);
    double norma_r = std::sqrt(dot(r, r));

    for (int i = 0; i < max_it; ++i) {
        m.H.multiplicar(p, w);
        double alfa = zz / dot(w, w);
        axpy(alfa, p, res.f);
        axpy(-alfa, w, r);
        m.Ht.multiplicar(r, z);
        double zz_novo = dot(z, z);
        double beta = zz_novo / zz;
        // p = z + beta·p
        cblas_dscal(static_cast<int>(p.size()), beta, p.data(), 1);
        axpy(1.0, z, p);
        zz = zz_novo;

        double norma_r_nova = std::sqrt(dot(r, r));
        double erro = std::fabs(norma_r_nova - norma_r);
        res.erros.push_back(erro);
        norma_r = norma_r_nova;
        res.iteracoes = i + 1;
        if (erro < tol) break;
    }
    return res;
}

Resultado cgne(const Modelo& m, const std::vector<double>& g, double tol, int max_it) {
    Resultado res;
    res.f.assign(m.H.colunas, 0.0);
    std::vector<double> r = g;
    std::vector<double> p, hp, htr;
    m.Ht.multiplicar(r, p);
    double rr = dot(r, r);
    double norma_r = std::sqrt(rr);

    for (int i = 0; i < max_it; ++i) {
        double alfa = rr / dot(p, p);
        axpy(alfa, p, res.f);
        m.H.multiplicar(p, hp);
        axpy(-alfa, hp, r);
        double rr_novo = dot(r, r);
        double beta = rr_novo / rr;
        // p = Hᵀ·r + beta·p
        m.Ht.multiplicar(r, htr);
        cblas_dscal(static_cast<int>(p.size()), beta, p.data(), 1);
        axpy(1.0, htr, p);
        rr = rr_novo;

        double norma_r_nova = std::sqrt(rr);
        double erro = std::fabs(norma_r_nova - norma_r);
        res.erros.push_back(erro);
        norma_r = norma_r_nova;
        res.iteracoes = i + 1;
        if (erro < tol) break;
    }
    return res;
}

}  // namespace reconstrucao
