// ggwave as it comes (ggwave/ stays untouched), and what its C interface leaves out: whether a sound has begun, and
// how much of its opening sign (16 tones, a third of a second) is there right now.
#include "ggwave/ggwave.h"
#undef GGWAVE_MAX_INSTANCES            // 4: too few for two conversations with their ears (ton.rs)
#define GGWAVE_MAX_INSTANCES 64
#include "../ggwave/src/ggwave.cpp"

extern "C" int lichat_ton_laeuft(int id) {
    return id >= 0 && id < GGWAVE_MAX_INSTANCES && g_instances[id] && g_instances[id]->rxReceiving();
}

extern "C" int lichat_ton_zeichen(int id) {
    if (!lichat_ton_laeuft(id)) return 0;
    const auto & now = g_instances[id]->rxSpectrum();
    int found = 0;
    for (int i = 0; i < 16; ++i) {                       // „audible fast“: pairs of tones from 40 on, the louder one alternates
        const int bin = 40 + 2*i;
        found += i%2 == 0 ? now[bin] > now[bin + 1] : now[bin] < now[bin + 1];
    }
    return found;
}
