"""Bind OpenCode request controls to its native model-options consumer."""

from alphadiana.harness.proxies.logprob_capture import apply_openai_logprob_request


def model_request_options(config, capture):
    """Provider SDK constructor options do not become completion request fields."""
    options = {
        key: config[key]
        for key in ("temperature", "top_p", "top_k", "max_tokens", "seed")
        if config.get(key) is not None
    }
    if config.get("enable_thinking") is not None:
        options["chat_template_kwargs"] = {"enable_thinking": config["enable_thinking"]}
    apply_openai_logprob_request(options, capture)
    return options
