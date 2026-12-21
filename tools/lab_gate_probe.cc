// Host-only driver. One byte per 10 ms frame. No sample data is printed.
#include <cstdio>
#include "local_terminal/lab_gate.h"

int main() {
    LabGate gate;
    int16_t frame[160];
    while (auto n = std::fread(frame, 1, sizeof(frame), stdin)) {
        if (n != sizeof(frame))
            return 1;
        std::putchar(gate.Pass(frame) ? '1' : '0');
    }
    return std::ferror(stdin) || std::ferror(stdout);
}
