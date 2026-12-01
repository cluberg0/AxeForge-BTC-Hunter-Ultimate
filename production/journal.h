#pragma once
#include <cstdint>
#include "esp_http_server.h"

// Inputs are fixed internal event codes, never settings, user text or log lines.
namespace journal {
enum class Level : uint8_t { Info, Warn, Error, Fatal };
enum class Code : uint8_t { Boot, Transition, Pll, Network, Sensors, Emergency, Ota, Heap, Storage };
void start();
void record(Code code, Level level, unsigned before, unsigned after, const char *reason);
esp_err_t download(httpd_req_t *req);
}
