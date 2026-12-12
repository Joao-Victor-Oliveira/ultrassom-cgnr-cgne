cmake_minimum_required(VERSION 3.16)
project(reconstrucao_cpp CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
set(CMAKE_CXX_FLAGS_RELEASE "-O3 -march=native")

set(BLA_VENDOR OpenBLAS)
find_package(BLAS REQUIRED)
find_path(CBLAS_INCLUDE cblas.h PATHS /usr/include/x86_64-linux-gnu/openblas-pthread)

add_compile_definitions(DADOS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/../Dados")

add_executable(operacoes_basicas operacoes_basicas.cpp)
target_include_directories(operacoes_basicas PRIVATE ${CBLAS_INCLUDE})
target_link_libraries(operacoes_basicas PRIVATE BLAS::BLAS)

find_package(OpenMP REQUIRED)

add_library(reconstrucao STATIC reconstrucao.cpp)
target_include_directories(reconstrucao PUBLIC ${CBLAS_INCLUDE})
target_link_libraries(reconstrucao PUBLIC BLAS::BLAS OpenMP::OpenMP_CXX)

add_executable(reconstruir reconstruir.cpp)
target_link_libraries(reconstruir PRIVATE reconstrucao)

find_package(Threads REQUIRED)

add_executable(servidor servidor.cpp)
target_include_directories(servidor PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/third_party)
target_link_libraries(servidor PRIVATE reconstrucao Threads::Threads)
