// Audit explicit GBNF using the pinned llama.cpp parser without a model.
#include "llama-grammar.h"
#include "nlohmann/json.hpp"

#include <iostream>
#include <sstream>

using json = nlohmann::ordered_json;

int main() {
    json input;
    std::cin >> input;
    const auto source = input.at("grammar").get<std::string>();
    auto *grammar = llama_grammar_init_impl(nullptr, source.c_str(), "root", false, nullptr, 0, nullptr, 0);
    if (!grammar) {
        std::cerr << "GBNF parse failed\n";
        return 1;
    }

    json accepts = json::array(), prefixes = json::array();
    for (const auto &sample : input.at("samples")) {
        auto *probe = llama_grammar_clone_impl(*grammar);
        bool prefix = true, complete = false;
        try {
            llama_grammar_accept_str(*probe, sample.get<std::string>());
            for (const auto &stack : llama_grammar_get_stacks(probe)) {
                if (stack.empty()) complete = true;
            }
        } catch (const std::exception &) {
            prefix = false;
        }
        accepts.push_back(prefix && complete);
        prefixes.push_back(prefix);
        llama_grammar_free_impl(probe);
    }

    llama_grammar_free_impl(grammar);
    std::cout << json({{"accepts", accepts}, {"legal_prefixes", prefixes}}).dump() << '\n';
}
