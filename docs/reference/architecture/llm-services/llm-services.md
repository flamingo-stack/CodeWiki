# Llm Services

The Llm Services module centralizes model construction and direct LLM requests for CodeWiki. It translates configuration into provider clients, selects the correct API protocol for each provider, applies stage-specific token and temperature settings, records usage, and provides a counted main-model/fallback chain for agent requests.

The module is implemented in `codewiki/src/be/llm_services.py`. Its primary public abstraction is `CountingFallbackModel`, supported by model factories and the synchronous-style `call_llm` helper used for direct completion requests.

## Responsibilities

The Llm Services module is responsible for:

- Constructing agent models for the main and fallback generation stages.
- Detecting whether an agent endpoint should use Anthropic Messages, OpenAI Responses, or OpenAI-compatible Chat Completions.
- Constructing an OpenAI-compatible client for clustering, generation, or fallback calls.
- Selecting stage-specific API keys, base URLs, model names, token limits, API versions, and temperature support.
- Retrying agent-model requests through the pydantic-ai SDK and composing a main/fallback model chain.
- Counting requests made through the fallback wrapper and logging progress every 100 requests.
- Recording completion usage after successful direct chat-completion calls.
- Converting provider failures into errors that include model, stage, endpoint, temperature, and token-limit context.

It does not own configuration parsing. The `Config` object from the core configuration area supplies the provider and stage values consumed here.

## Position in the System

The module sits between CodeWiki orchestration or analysis workflows and external LLM providers. Agent orchestration uses pydantic-ai `Model` instances, while lower-level clustering or utility workflows can use the OpenAI client returned by `create_openai_client` or the response returned by `call_llm`.

```mermaid
flowchart LR
    Config["Config"] --> Services["Llm Services"]
    Orchestrator["Agent Orchestrator"] --> Services
    Analysis["Analysis and Clustering"] --> Services
    Services --> Pydantic["pydantic-ai Models"]
    Services --> OpenAIClient["OpenAI Client"]
    Pydantic --> Anthropic["Anthropic Messages API"]
    Pydantic --> Responses["OpenAI Responses API"]
    Pydantic --> Chat["OpenAI-Compatible Chat API"]
    OpenAIClient --> Chat
    Services --> Usage["Usage Tracker"]
    Services --> Logs["Application Logs"]
```

The diagram describes logical relationships, not a separate service process. The module runs in the CodeWiki process and communicates with providers over the configured endpoint URLs.

## Main Components

### Counting Fallback Model

`CountingFallbackModel` subclasses pydantic-ai `FallbackModel`. Its asynchronous `request` method increments the module-level request counter before delegating to the parent implementation. The wrapper therefore preserves fallback behavior while making request volume visible in logs.

The counter is reset with `reset_request_counter(module_name)`. The current module name is stored alongside the count and appears in the progress message emitted every 100 requests. Since the counter is module-level process state, it is intended for operational progress reporting rather than durable metrics or request accounting.

### Agent Model Factories

`create_main_model` and `create_fallback_model` are small stage-specific entry points. Both delegate to `_create_agent_model`, which reads values such as the stage model name, base URL, API key, token limit, temperature, and temperature-support flag from `Config`.

`create_fallback_models` creates both models and returns a `CountingFallbackModel` containing the main model followed by the fallback model. If a request cannot be completed by the main model, pydantic-ai can try the fallback model according to its fallback semantics.

```mermaid
flowchart TD
    ConfigInput["Config"] --> MainFactory["create_main_model"]
    ConfigInput --> FallbackFactory["create_fallback_model"]
    MainFactory --> MainBuilder["_create_agent_model main"]
    FallbackFactory --> FallbackBuilder["_create_agent_model fallback"]
    MainBuilder --> MainModel["Main Model"]
    FallbackBuilder --> FallbackModel["Fallback Model"]
    MainModel --> Chain["CountingFallbackModel"]
    FallbackModel --> Chain
    Chain --> Agent["Agent Request"]
```

### Provider Selection

`_agent_api` selects the wire protocol from the hostname in the configured base URL:

- Hosts equal to `anthropic.com` or ending in `.anthropic.com` select the native Anthropic Messages API.
- `api.openai.com` selects the OpenAI Responses API.
- Every other host selects OpenAI-compatible Chat Completions.

This allows compatible gateways and self-hosted endpoints to remain on the chat-completions path while using provider-native behavior for the known Anthropic and OpenAI hosts.

For Anthropic, the builder removes a trailing `/v1` before constructing `AnthropicProvider`, because the SDK appends the Messages API path itself. It also enables instruction, tool-definition, and general Anthropic prompt caching settings. For OpenAI and compatible endpoints, it creates an `OpenAIProvider`; the exact model class is `OpenAIResponsesModel` for the Responses API and the version-compatible `OpenAIModel` alias for Chat Completions.

The import compatibility aliases support both pydantic-ai naming schemes: newer releases expose `OpenAIChatModel` and `OpenAIChatModelSettings`, while older releases expose `OpenAIModel` and `OpenAIModelSettings`.

### Cluster Model Factory

`create_cluster_model` constructs an OpenAI-compatible pydantic-ai model for module clustering. It validates the cluster base URL and API key, then applies cluster-specific token and temperature settings. An optional cluster API version is read and used to prepare header information, although the current pydantic-ai `OpenAIProvider` construction does not pass that header through; the source documents this compatibility limitation.

Unlike the agent factory, the cluster factory always returns the OpenAI-compatible model alias. It is intended for a clustering path that speaks the OpenAI-compatible interface, including compatible proxy providers.

### Direct OpenAI Client

`create_openai_client` returns an `openai.OpenAI` client. It chooses the stage by comparing the requested model name with `config.cluster_model` and `config.fallback_model`; all other models use the main or generation settings.

The selected stage determines:

- Base URL and API key.
- Optional provider API version.
- Error-message stage name.

If an API version is configured, it is sent as an `anthropic-version` default header. This is useful when an Anthropic-compatible service is exposed through an OpenAI-compatible client. The function validates the URL and key before constructing the client and raises a descriptive `ValueError` when either is missing.

## Configuration Contract

The module expects `Config` to expose separate values for the main, fallback, and cluster stages. The exact fields used include:

| Stage | Model | Endpoint | Credentials | Optional behavior |
| --- | --- | --- | --- | --- |
| Main or generation | `main_model` | `main_base_url` | `main_api_key` | `main_max_tokens`, `main_temperature`, `main_temperature_supported`, `main_api_version` |
| Fallback | `fallback_model` | `fallback_base_url` | `fallback_api_key` | `fallback_max_tokens`, `fallback_temperature`, `fallback_temperature_supported`, `fallback_api_version` |
| Cluster | `cluster_model` | `cluster_base_url` | `cluster_api_key` | `cluster_max_tokens`, `cluster_temperature`, `cluster_temperature_supported`, `cluster_api_version` |

A missing stage URL or key fails fast with a `ValueError` that identifies the stage and suggests the corresponding CLI option. The model factories also use `get_max_output_tokens` when a stage-specific maximum is absent.

### Token Limits

`get_max_output_tokens` reads `MAX_OUTPUT_TOKENS` and defaults to `16384`. Invalid values are logged and replaced by the default. Stage-specific configuration values take precedence over this environment fallback.

`get_model_max_token_field` selects the request parameter name for direct OpenAI-compatible calls. It reads:

- `CODEWIKI_CLUSTER_MAX_TOKEN_FIELD` for clustering.
- `CODEWIKI_GENERATION_MAX_TOKEN_FIELD` for the main generation stage.
- `CODEWIKI_FALLBACK_MAX_TOKEN_FIELD` for fallback calls.

The default field is `max_tokens`. Set a stage field to `max_completion_tokens` for reasoning-style models that require that parameter. Agent-model settings currently use the `max_tokens` setting expected by the pydantic-ai model classes.

### Temperature Support

Each stage has a `*_temperature_supported` flag. When false, the module omits temperature from both pydantic-ai settings and direct chat-completion keyword arguments. This prevents unsupported providers or reasoning models from receiving an invalid parameter.

The direct `call_llm` function accepts a temperature argument, but the stage capability flag remains authoritative: the value is only transmitted when the selected model supports custom temperature.

## Direct Completion Flow

`call_llm(prompt, config, model=None, temperature=0.0)` provides a direct, non-agent completion path. When no model is supplied, it uses `config.main_model`. The selected model determines the stage, endpoint used for diagnostics, maximum output token value, token-field name, and temperature capability.

The request uses a single user message:

1. Resolve the model and stage.
2. Log model, endpoint, prompt size, approximate token count, and temperature.
3. Build the stage-appropriate OpenAI client.
4. Resolve the maximum output token value and parameter field.
5. Add temperature only when supported.
6. Send `chat.completions.create` with the model and user prompt.
7. Record the completion through `record_completion`.
8. Return the first response choice's message content.

```mermaid
sequenceDiagram
    participant Caller as Caller
    participant Service as Llm Services
    participant Config as Config
    participant Client as OpenAI Client
    participant Provider as LLM Provider
    participant Tracker as Usage Tracker
    Caller->>Service: call_llm(prompt, config, model, temperature)
    Service->>Config: Resolve stage settings
    Service->>Client: create_openai_client(config, model)
    Service->>Provider: chat.completions.create(request)
    Provider-->>Service: Completion response
    Service->>Tracker: record_completion(model, response)
    Service-->>Caller: Response content
```

The response token count in logs is an approximation based on response characters divided by four. It is for human-readable diagnostics and is not a substitute for provider usage metadata.

## Agent Request Flow

Agent requests use the pydantic-ai model factories rather than `call_llm`. The pydantic-ai SDK is configured with `AGENT_MODEL_MAX_RETRIES = 6`, so an individual SDK call retries dropped connections, rate limits, and server-side failures before the broader orchestration layer handles a failed run.

For the fallback chain, every request enters `CountingFallbackModel.request`, increments the process counter, and is delegated to pydantic-ai. The main model is attempted first and the fallback model is available when the main request fails under the fallback model's policy.

```mermaid
flowchart TD
    Request["Agent Request"] --> Counter["CountingFallbackModel.request"]
    Counter --> Main["Main Agent Model"]
    Main --> MainResult{{"Request succeeds?"}}
    MainResult -->|"Yes"| ReturnMain["Return Main Result"]
    MainResult -->|"No"| Fallback["Fallback Agent Model"]
    Fallback --> FallbackResult{{"Fallback succeeds?"}}
    FallbackResult -->|"Yes"| ReturnFallback["Return Fallback Result"]
    FallbackResult -->|"No"| Error["Propagate Agent Failure"]
```

## Error Handling

The module validates required configuration before making requests and uses two error styles:

- Factory and client-construction errors are `ValueError` instances describing the missing stage URL or API key and the relevant configuration or CLI field.
- Direct request failures are wrapped in `RuntimeError`. OpenAI SDK failures include the stage, model, base URL, temperature support, maximum token value, selected token-field name, and original exception type and message. Unexpected failures are wrapped with the stage, model, exception type, and message.

Provider errors are not silently converted into empty responses. Callers can use the contextual exception to identify whether the problem is credentials, endpoint selection, unsupported request parameters, or provider availability.

## Logging and Observability

The module uses the standard Python logging system with a logger associated with this module. It logs:

- Provider protocol and endpoint selected for each agent model.
- Direct-call stage, model, endpoint, prompt size, approximate input tokens, and temperature.
- Maximum output tokens and the parameter field sent to the provider.
- Whether temperature was included.
- Response size and an abbreviated response preview.
- Every 100 requests counted by `CountingFallbackModel`.

Prompt and response previews are truncated to 150 characters, but logs still contain portions of user-provided content. Deployments should apply normal log access controls and avoid enabling verbose logs where prompts may contain sensitive repository data.

## Operational Considerations

- Configure a base URL and API key independently for every stage that the workflow can use.
- Use the native Anthropic hostname when Anthropic prompt caching and Messages API behavior are desired.
- Use `api.openai.com` for the Responses API path required by supported OpenAI reasoning models.
- Use a compatible gateway hostname for Chat Completions, and verify that it supports the selected token field and temperature behavior.
- Set the stage-specific token-field environment variable when a provider requires `max_completion_tokens`.
- Set the corresponding `*_temperature_supported` flag to false for models that reject custom temperature.
- Treat the request counter as process-local logging state. Use the usage tracker for completion accounting rather than deriving totals from the counter.
- Keep API keys in configuration mechanisms appropriate for the deployment and do not expose them in logs or generated documentation.

## Public API Summary

| Symbol | Purpose |
| --- | --- |
| `reset_request_counter` | Reset the progress counter and associate it with a module name. |
| `increment_request_counter` | Increment the counter and log every 100 requests. |
| `get_max_output_tokens` | Read `MAX_OUTPUT_TOKENS` with a safe default. |
| `get_model_max_token_field` | Select the stage-specific direct-client token parameter. |
| `create_main_model` | Build the configured main pydantic-ai agent model. |
| `create_fallback_model` | Build the configured fallback pydantic-ai agent model. |
| `create_cluster_model` | Build the configured cluster model. |
| `create_fallback_models` | Build a counted main/fallback model chain. |
| `create_openai_client` | Build a stage-aware OpenAI client. |
| `call_llm` | Execute and track one direct chat-completion request. |
| `CountingFallbackModel` | Count and log requests passing through a fallback chain. |

## Summary

The Llm Services module is the provider boundary for CodeWiki's language-model work. It combines stage-aware configuration, provider-specific protocol selection, pydantic-ai agent models, direct OpenAI-compatible calls, fallback behavior, request diagnostics, and usage recording. Keeping these concerns in one module lets orchestration and analysis code request model capabilities without duplicating endpoint selection, authentication validation, token handling, or error context.
