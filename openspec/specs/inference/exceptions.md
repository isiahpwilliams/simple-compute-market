---
tags: [repository, deployment]
---

# Inference exceptions

This file lists this capability's exceptions to shared guidance, as
[`rules.md`, "When an exception is expected"](../../../docs/guidance/engineering/rules.md#when-an-exception-is-expected)
admits them. How the metering service reads its routes is the companion's
["Role composition over the family kit"](architecture.md#role-composition-over-the-family-kit).

## Exceptions to shared guidance

| Shared rule | Kind | Here | Reason |
|---|---|---|---|
| [`deployment.md`, "A deployment does not wait on a service's dependencies"](../../../docs/guidance/engineering/deployment.md#a-deployment-does-not-wait-on-a-services-dependencies): a service that can do no meaningful work without a dependency exits when it is unreachable, and the orchestrator's restarts are its retries | overrides | The metering service, which can serve nothing until it has read its routes from the inference authority, stays up when it starts with the authority unreachable: until it has first read them it answers `503`, with the cause at `/health`, and reads them again until the authority answers ([spec](spec.md#requirement-one-meter-serves-the-routes-its-configuration-names)) | A meter that stays up keeps the cause readable at `/health`, and is ready within seconds of the authority answering, where an orchestrator's restart back-off can add minutes to an outage already over. Until its routes are read, its readiness keeps buyers' requests from it, so exiting would protect nobody |
