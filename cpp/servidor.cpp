// Servidor de reconstrução de imagens — versão C++ (cpp-httplib + pool de workers).
// Contrato da API em docs/api.yaml (idêntico ao servidor JavaScript).
// Uso: servidor [--porta 8002] [--workers 4] [--threads-por-worker 1] [--politica sjf|fifo]
//               [--latencia-alvo 3] [--fila-max 0] [--memoria-max 0] [--threads-http 64]
//
// Rotinas de controle de saturação (docs/DECISOES.md, D18–D21):
//   --latencia-alvo S  recusa (503) sinais cuja espera estimada na fila passe de S segundos (0 = desligado)
//   --politica sjf     menor tarefa primeiro (modelo 2 antes do 1), com envelhecimento
//   --fila-max N       limite rígido de tarefas na fila (0 = sem limite)
//   --memoria-max MiB  recusa (503) enquanto o RSS do processo passar do limite (0 = desligado)
#include <cblas.h>
#include <omp.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <fstream>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <string>
#include <thread>
#include <vector>

#include "httplib.h"
#include "reconstrucao.hpp"

using namespace reconstrucao;
using relogio = std::chrono::steady_clock;

// custo inicial estimado por modelo (s), medido com 4 workers concorrentes; depois aprendido por média móvel
static const std::map<int, double> CUSTO_INICIAL = {{1, 1.2}, {2, 0.3}};
constexpr double PESO_MEDIA_MOVEL = 0.2;
constexpr double ENVELHECIMENTO_PADRAO_S = 5.0;

static std::string agora() {
    auto t = std::chrono::system_clock::now();
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(t.time_since_epoch()).count() % 1000;
    std::time_t s = std::chrono::system_clock::to_time_t(t);
    std::tm local{};
    localtime_r(&s, &local);
    char data[32], fuso[8];
    std::strftime(data, sizeof(data), "%Y-%m-%dT%H:%M:%S", &local);
    std::strftime(fuso, sizeof(fuso), "%z", &local);  // -0300 -> -03:00 (mesmo formato do servidor JavaScript)
    char saida[48];
    std::snprintf(saida, sizeof(saida), "%s.%03lld%.3s:%s", data, static_cast<long long>(ms), fuso, fuso + 3);
    return saida;
}

static double segundos(relogio::duration d) { return std::chrono::duration<double>(d).count(); }

static double rss_mib() {
    std::ifstream statm("/proc/self/statm");
    long total = 0, residente = 0;
    statm >> total >> residente;
    return residente * static_cast<double>(sysconf(_SC_PAGE_SIZE)) / 1048576.0;
}

static std::string json_str(const std::string& s) {
    std::string r = "\"";
    for (char c : s) {
        if (c == '"' || c == '\\') r += '\\';
        r += c;
    }
    return r + "\"";
}

static std::string json_opt(const std::string& s) { return s.empty() ? "null" : json_str(s); }

static std::string fmt(double v, const char* f = "%.3f") {
    char b[32];
    std::snprintf(b, sizeof(b), f, v);
    return b;
}

struct Tarefa {
    int id = 0;
    std::string cliente, sinal, algoritmo;
    int modelo = 0;
    std::vector<double> g, f;
    std::string estado = "na_fila", recebido_em = agora(), inicio, fim;
    relogio::time_point chegada = relogio::now(), t_inicio;
    int iteracoes = -1;
    double erro_final = 0, duracao_ms = 0;
};
using TarefaPtr = std::shared_ptr<Tarefa>;

struct Config {
    int workers = 4, threads_por_worker = 1, fila_max = 0;
    std::string politica = "sjf";
    double latencia_alvo = 3, memoria_max = 0;
};

class Servidor {
public:
    explicit Servidor(const Config& c) : cfg_(c), custo_(CUSTO_INICIAL) {
        envelhecimento_ = cfg_.latencia_alvo > 0 ? cfg_.latencia_alvo : ENVELHECIMENTO_PADRAO_S;
        for (int n : {1, 2}) modelos_.emplace(n, carregar_modelo(n));
        for (int i = 0; i < cfg_.workers; ++i) threads_.emplace_back([this] { laco_worker(); });
    }

    const Modelo& modelo(int n) const { return modelos_.at(n); }

    // devolve 0 se aceita, ou o Retry-After (s) se recusada
    int submeter(const TarefaPtr& t) {
        std::lock_guard<std::mutex> lk(trava_);
        int retry = 0;
        if (cfg_.memoria_max > 0 && rss_mib() > cfg_.memoria_max) {
            retry = 2;
        } else if (cfg_.fila_max > 0 && static_cast<int>(fila_.size()) >= cfg_.fila_max) {
            retry = 1;
        } else if (cfg_.latencia_alvo > 0) {
            double espera = (trabalho_pendente(nullptr) + custo_[t->modelo]) / cfg_.workers;
            if (espera > cfg_.latencia_alvo) retry = std::max(1, static_cast<int>(std::ceil(espera - cfg_.latencia_alvo)));
        }
        if (retry) {
            ++rejeitadas_;
            return retry;
        }
        t->id = ++ultimo_id_;
        tarefas_[t->id] = t;
        fila_.push_back(t);
        cv_.notify_one();
        return 0;
    }

    TarefaPtr buscar(int id) {
        std::lock_guard<std::mutex> lk(trava_);
        auto it = tarefas_.find(id);
        return it == tarefas_.end() ? nullptr : it->second;
    }

    std::string json(const TarefaPtr& t) {
        std::lock_guard<std::mutex> lk(trava_);
        bool pronta = t->iteracoes >= 0;
        double proxima = 0;
        if (t->estado == "na_fila")
            proxima = (trabalho_pendente(t) + custo_[t->modelo]) / cfg_.workers;
        else if (t->estado == "executando")
            proxima = std::max(0.05, custo_[t->modelo] - segundos(relogio::now() - t->t_inicio));
        return "{\"id\": " + std::to_string(t->id) + ", \"cliente\": " + json_str(t->cliente) +
               ", \"sinal\": " + json_str(t->sinal) + ", \"modelo\": " + std::to_string(t->modelo) +
               ", \"algoritmo\": " + json_str(t->algoritmo) + ", \"estado\": " + json_str(t->estado) +
               ", \"lado\": " + std::to_string(modelos_.at(t->modelo).lado) +
               ", \"recebido_em\": " + json_str(t->recebido_em) + ", \"inicio\": " + json_opt(t->inicio) +
               ", \"fim\": " + json_opt(t->fim) +
               ", \"iteracoes\": " + (pronta ? std::to_string(t->iteracoes) : "null") +
               ", \"erro_final\": " + (pronta ? fmt(t->erro_final, "%.6e") : "null") +
               ", \"duracao_ms\": " + (pronta ? fmt(t->duracao_ms, "%.2f") : "null") +
               ", \"proxima_consulta_s\": " + fmt(proxima) + "}";
    }

    std::string status() {
        std::lock_guard<std::mutex> lk(trava_);
        return "{\"servidor\": \"cpp\", \"workers\": " + std::to_string(cfg_.workers) +
               ", \"threads_por_worker\": " + std::to_string(cfg_.threads_por_worker) +
               ", \"politica\": " + json_str(cfg_.politica) + ", \"latencia_alvo\": " + fmt(cfg_.latencia_alvo) +
               ", \"fila_max\": " + std::to_string(cfg_.fila_max) + ", \"memoria_max\": " + fmt(cfg_.memoria_max, "%.1f") +
               ", \"fila\": " + std::to_string(fila_.size()) + ", \"executando\": " + std::to_string(em_execucao_.size()) +
               ", \"concluidas\": " + std::to_string(concluidas_) + ", \"recebidas\": " + std::to_string(tarefas_.size()) +
               ", \"rejeitadas\": " + std::to_string(rejeitadas_) + ", \"memoria_mib\": " + fmt(rss_mib(), "%.1f") +
               ", \"custo_estimado_s\": {\"1\": " + fmt(custo_[1]) + ", \"2\": " + fmt(custo_[2]) + "}}";
    }

private:
    // ordem em que a fila será atendida
    std::vector<TarefaPtr> ordem_da_fila() const {
        std::vector<TarefaPtr> ordem(fila_.begin(), fila_.end());
        if (cfg_.politica == "sjf")
            std::stable_sort(ordem.begin(), ordem.end(),
                             [this](const TarefaPtr& a, const TarefaPtr& b) { return custo_.at(a->modelo) < custo_.at(b->modelo); });
        return ordem;
    }

    // segundos de trabalho à frente: restante das tarefas em execução + fila (até `ate`, exclusive)
    double trabalho_pendente(const TarefaPtr& ate) const {
        auto t_agora = relogio::now();
        double total = 0;
        for (const auto& t : em_execucao_) total += std::max(0.0, custo_.at(t->modelo) - segundos(t_agora - t->t_inicio));
        for (const auto& t : ordem_da_fila()) {
            if (t == ate) break;
            total += custo_.at(t->modelo);
        }
        return total;
    }

    TarefaPtr retirar() {
        auto escolhida = fila_.begin();
        if (cfg_.politica == "sjf" && segundos(relogio::now() - fila_.front()->chegada) < envelhecimento_)
            escolhida = std::min_element(fila_.begin(), fila_.end(), [this](const TarefaPtr& a, const TarefaPtr& b) {
                return custo_.at(a->modelo) < custo_.at(b->modelo);  // min_element mantém a mais antiga no empate
            });
        TarefaPtr t = *escolhida;
        fila_.erase(escolhida);
        return t;
    }

    void laco_worker() {
        omp_set_num_threads(cfg_.threads_por_worker);
        for (;;) {
            TarefaPtr t;
            {
                std::unique_lock<std::mutex> lk(trava_);
                cv_.wait(lk, [this] { return !fila_.empty(); });
                t = retirar();
                em_execucao_.insert(t);
                t->estado = "executando";
                t->inicio = agora();
                t->t_inicio = relogio::now();
            }
            Resultado r = t->algoritmo == "cgne" ? cgne(modelos_.at(t->modelo), t->g)
                                                 : cgnr(modelos_.at(t->modelo), t->g);
            double duracao = segundos(relogio::now() - t->t_inicio);
            {
                std::lock_guard<std::mutex> lk(trava_);
                t->f = std::move(r.f);
                std::vector<double>().swap(t->g);
                t->iteracoes = r.iteracoes;
                t->erro_final = r.erros.back();
                t->duracao_ms = duracao * 1e3;
                t->estado = "concluida";
                t->fim = agora();
                em_execucao_.erase(t);
                ++concluidas_;
                custo_[t->modelo] += PESO_MEDIA_MOVEL * (duracao - custo_[t->modelo]);
            }
        }
    }

    Config cfg_;
    double envelhecimento_;
    std::map<int, double> custo_;
    std::map<int, Modelo> modelos_;
    std::mutex trava_;
    std::condition_variable cv_;
    std::vector<TarefaPtr> fila_;
    std::set<TarefaPtr> em_execucao_;
    std::map<int, TarefaPtr> tarefas_;
    int ultimo_id_ = 0, concluidas_ = 0, rejeitadas_ = 0;
    std::vector<std::thread> threads_;
};

static void erro(httplib::Response& res, int codigo, const std::string& msg) {
    res.status = codigo;
    res.set_content("{\"detail\": " + json_str(msg) + "}", "application/json");
}

int main(int argc, char** argv) {
    int porta = 8002, threads_http = 64;
    Config cfg;
    for (int i = 1; i + 1 < argc; i += 2) {
        std::string a = argv[i], v = argv[i + 1];
        if (a == "--porta") porta = std::stoi(v);
        else if (a == "--workers") cfg.workers = std::stoi(v);
        else if (a == "--threads-por-worker") cfg.threads_por_worker = std::stoi(v);
        else if (a == "--fila-max") cfg.fila_max = std::stoi(v);
        else if (a == "--politica" && (v == "fifo" || v == "sjf")) cfg.politica = v;
        else if (a == "--latencia-alvo") cfg.latencia_alvo = std::stod(v);
        else if (a == "--memoria-max") cfg.memoria_max = std::stod(v);
        else if (a == "--threads-http") threads_http = std::stoi(v);
        else {
            std::fprintf(stderr, "opção inválida: %s %s\n", a.c_str(), v.c_str());
            return 1;
        }
    }
    openblas_set_num_threads(1);  // o paralelismo vem dos workers (docs/DECISOES.md, D10)

    Servidor srv(cfg);
    httplib::Server http;
    // cpp-httplib dedica uma thread a cada conexão keep-alive; o pool padrão (8) esgota com
    // 6 clientes × 2 conexões + monitor e as demais conexões ficam esperando (docs/DECISOES.md, D22)
    http.new_task_queue = [threads_http] { return new httplib::ThreadPool(threads_http); };

    http.Post("/reconstrucoes", [&](const httplib::Request& req, httplib::Response& res) {
        for (const char* p : {"cliente", "sinal", "modelo"})
            if (!req.has_param(p)) return erro(res, 400, std::string("parâmetro obrigatório: ") + p);
        auto t = std::make_shared<Tarefa>();
        t->cliente = req.get_param_value("cliente");
        t->sinal = req.get_param_value("sinal");
        t->modelo = std::atoi(req.get_param_value("modelo").c_str());
        t->algoritmo = req.has_param("algoritmo") ? req.get_param_value("algoritmo") : "cgnr";
        if (t->modelo != 1 && t->modelo != 2) return erro(res, 400, "modelo inválido: " + req.get_param_value("modelo"));
        if (t->algoritmo != "cgnr" && t->algoritmo != "cgne") return erro(res, 400, "algoritmo inválido: " + t->algoritmo);
        size_t esperado = srv.modelo(t->modelo).H.linhas;
        if (req.body.size() != esperado * sizeof(double))
            return erro(res, 400, "sinal deve ter " + std::to_string(esperado) + " float64 (" +
                                      std::to_string(esperado * 8) + " bytes), recebido " +
                                      std::to_string(req.body.size()) + " bytes");
        t->g.resize(esperado);
        std::memcpy(t->g.data(), req.body.data(), req.body.size());
        if (int retry = srv.submeter(t)) {
            res.status = 503;
            res.set_header("Retry-After", std::to_string(retry));
            res.set_content("{\"erro\": \"servidor saturado\", \"retry_after_s\": " + std::to_string(retry) + "}",
                            "application/json");
            return;
        }
        res.status = 202;
        res.set_content("{\"id\": " + std::to_string(t->id) + ", \"estado\": \"na_fila\"}", "application/json");
    });

    http.Get(R"(/reconstrucoes/(\d+))", [&](const httplib::Request& req, httplib::Response& res) {
        auto t = srv.buscar(std::stoi(req.matches[1]));
        if (!t) return erro(res, 404, "reconstrução inexistente");
        res.set_content(srv.json(t), "application/json");
    });

    http.Get(R"(/reconstrucoes/(\d+)/imagem)", [&](const httplib::Request& req, httplib::Response& res) {
        auto t = srv.buscar(std::stoi(req.matches[1]));
        if (!t) return erro(res, 404, "reconstrução inexistente");
        if (t->estado != "concluida") return erro(res, 409, "reconstrução ainda não concluída");
        res.set_content(std::string(reinterpret_cast<const char*>(t->f.data()), t->f.size() * sizeof(double)),
                        "application/octet-stream");
    });

    http.Get("/status", [&](const httplib::Request&, httplib::Response& res) {
        res.set_content(srv.status(), "application/json");
    });

    std::printf("servidor C++ na porta %d (%d workers × %d threads, política %s, latência-alvo %.1f s)\n", porta,
                cfg.workers, cfg.threads_por_worker, cfg.politica.c_str(), cfg.latencia_alvo);
    std::fflush(stdout);
    if (!http.listen("0.0.0.0", porta)) {
        std::fprintf(stderr, "não foi possível escutar na porta %d\n", porta);
        return 1;
    }
}
