/* Functional regression only. Reuse one cache across prompts and backends
 * to catch unintended reads from a previous generation. */
#include "prompt_data.inc"
int main(void) {
    xs_enable_vector();
    init_model_weights();
    int32_t logits[VOCAB_SIZE] __attribute__((aligned(16)));
    for (int p = 0; p < VOCAB_SIZE; p++) {
        for (int b = BACKEND_SCALAR; b <= BACKEND_VDOTACC; b++) {
            int token = p;
            for (int s = 0; s < GEN_STEPS; s++) {
                token = forward_llama_step((BackendKind)b, token, s, logits);
                if (token != expected_tokens[p][s]) {
                    printf("TOKEN_FAIL %d %d %d %d\n", p,b,s,token);
                    return 1;
                }
                for (int v = 0; v < VOCAB_SIZE; v++)
                    if (logits[v] != expected_logits[p][s][v]) {
                        printf("LOGIT_FAIL %d %d %d %d\n", p,b,s,v);
                        return 1;
                    }
            }
        }
    }
    printf("PROMPTS_PASS %d %d\n", VOCAB_SIZE, VOCAB_SIZE*4*GEN_STEPS*VOCAB_SIZE);
    return 0;
}
