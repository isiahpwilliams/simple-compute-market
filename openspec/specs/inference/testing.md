---
tags: [repository, testing]
---

# Testing the inference market

How the inference meter's suite divides between a scripted model server and a running
one. Where each part runs, and what gates it, is
[`TESTING.md`, "Integration Tests"](../../../docs/development/TESTING.md#2-integration-tests).

## The meter's reading of vLLM's usage

The meter's application integration tests
(`domains/inference/meter-service/tests/integration/`) script the model server at its HTTP
boundary, and the inference lane runs a model stub, so each charge they prove rests on how
a model server is taken to report usage. The external-process tests beside them
(`domains/inference/meter-service/tests/vllm/`) hold that to a running vLLM, with the meter
and the real inference service in process in front of it. They show that:

- a client leaving a stream of one prompt's several choices, or of several prompts', is
  charged each choice's tokens and each prompt's once, on a `continuous_usage` route;
- an unstreamed answer, and a stream read to its end, are each charged the usage vLLM
  reports, on a route without it. vLLM reports it in the two forms the model stub answers
  in: in the body, and in a stream's one last chunk, which carries no choices.

A running vLLM cannot be held, so the client leaves on an event, every choice having
reached it several times. One chunk of each would not do: vLLM's count is cumulative, and
after one token it equals a count of that chunk alone.

What a cut stream should cost is derived apart from the usage the meter reads: from the
tokens vLLM's `logprobs` list in the bytes the meter had read when it closed the stream,
and from each prompt asked of vLLM alone. An expectation read from the cumulative usage
would repeat the meter's own reading of it.

The server is the development stack's: its image, model, command, environment and shared
memory are read from the stack's rendered `vllm` profile, which pins the image by digest
and the model by revision, so the tests and the stack cannot name different builds.
