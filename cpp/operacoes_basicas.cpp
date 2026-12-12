// Atividade 2: operações básicas MN = M*N, aM = a*M, Ma = M*a com CBLAS (OpenBLAS).
#include <cblas.h>

#include <cmath>
#include <cstdio>
#include <fstream>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

struct Matriz {
    int linhas = 0, colunas = 0;
    std::vector<double> dados;  // row-major
};

static const std::string BIN = std::string(DADOS_DIR) + "/bin/";

static Matriz carregar(const std::string& nome) {
    std::ifstream js(BIN + nome + ".json");
    std::stringstream ss;
    ss << js.rdbuf();
    std::smatch m;
    std::string txt = ss.str();
    if (!std::regex_search(txt, m, std::regex(R"("linhas":\s*(\d+),\s*"colunas":\s*(\d+))")))
        throw std::runtime_error("metadados inválidos: " + nome);
    Matriz r;
    r.linhas = std::stoi(m[1]);
    r.colunas = std::stoi(m[2]);
    r.dados.resize(static_cast<size_t>(r.linhas) * r.colunas);
    std::ifstream bin(BIN + nome + ".f64", std::ios::binary);
    bin.read(reinterpret_cast<char*>(r.dados.data()), r.dados.size() * sizeof(double));
    return r;
}

// C = op(A) * op(B), com transposição opcional de cada operando
static Matriz multiplicar(const Matriz& A, bool transA, const Matriz& B, bool transB) {
    int m = transA ? A.colunas : A.linhas;
    int k = transA ? A.linhas : A.colunas;
    int n = transB ? B.linhas : B.colunas;
    Matriz C;
    C.linhas = m;
    C.colunas = n;
    C.dados.assign(static_cast<size_t>(m) * n, 0.0);
    cblas_dgemm(CblasRowMajor, transA ? CblasTrans : CblasNoTrans, transB ? CblasTrans : CblasNoTrans,
                m, n, k, 1.0, A.dados.data(), A.colunas, B.dados.data(), B.colunas, 0.0, C.dados.data(), n);
    return C;
}

static void conferir(const char* rotulo, const Matriz& obtido, const Matriz& esperado) {
    double erro = 0;
    bool ok = obtido.dados.size() == esperado.dados.size();
    for (size_t i = 0; ok && i < obtido.dados.size(); ++i) {
        double d = std::fabs(obtido.dados[i] - esperado.dados[i]);
        erro = std::fmax(erro, d);
        ok = d <= 1e-4 * std::fabs(esperado.dados[i]) + 1e-8;
    }
    std::printf("%s: %s (erro máx %.3g)\n", rotulo, ok ? "OK" : "FALHOU", erro);
}

int main() {
    Matriz M = carregar("M"), N = carregar("N"), a = carregar("a");

    conferir("MN = M * N", multiplicar(M, false, N, false), carregar("MN"));
    conferir("aM = a * M", multiplicar(a, false, M, false), carregar("aM"));
    // a é vetor linha 1x10; para M * a ser definido, usa-se a como coluna (10x1)
    Matriz Ma = multiplicar(M, false, a, true);
    std::printf("Ma = M * aᵀ (sem gabarito):");
    for (double v : Ma.dados) std::printf(" %.4f", v);
    std::printf("\n");
}
