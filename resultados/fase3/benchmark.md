| Modelo | Alg. | Implementação | Carga H (ms) | Reconstrução (ms) | Iterações | CPU médio | RSS pico (MiB) |
|---|---|---|---|---|---|---|---|
| 2 | CGNR | JavaScript (Node.js) | 116 | 313.0 ± 26.4 | 10 | 100% | 221 |
| 2 | CGNR | C++ 1 thread | 95 | 146.0 ± 6.7 | 10 | 97% | 153 |
| 2 | CGNR | C++ 8 threads | 76 | 99.4 ± 9.8 | 10 | 688% | 153 |
| 2 | CGNE | JavaScript (Node.js) | 108 | 325.4 ± 33.3 | 10 | 100% | 263 |
| 2 | CGNE | C++ 1 thread | 78 | 145.2 ± 7.9 | 10 | 97% | 153 |
| 2 | CGNE | C++ 8 threads | 71 | 100.5 ± 9.8 | 10 | 689% | 153 |
| 1 | CGNR | JavaScript (Node.js) | 530 | 1308.8 ± 43.5 | 10 | 100% | 1024 |
| 1 | CGNR | C++ 1 thread | 321 | 649.0 ± 39.3 | 10 | 99% | 641 |
| 1 | CGNR | C++ 8 threads | 294 | 428.8 ± 59.5 | 10 | 706% | 641 |
| 1 | CGNE | JavaScript (Node.js) | 445 | 1430.0 ± 109.3 | 10 | 100% | 1024 |
| 1 | CGNE | C++ 1 thread | 310 | 628.4 ± 13.6 | 10 | 99% | 641 |
| 1 | CGNE | C++ 8 threads | 309 | 389.3 ± 17.7 | 10 | 716% | 641 |
