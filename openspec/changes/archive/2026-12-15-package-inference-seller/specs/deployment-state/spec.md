## ADDED Requirements

### Requirement: An inference seller's stack is generated from one document

The repository MUST publish a tool that generates an inference seller's Compose stack
from one document the seller edits, with no repository checkout. From that document it
MUST write the authority's profile and route-definitions document, the metering service's
profile, the storefront's public configuration, the Compose file and the values that file
reads, each in a form the service it is for already reads. A fact two services state MUST
be written to both from the one document: each service's public identity wherever another
trusts it, each model's route identity, served name and public address, and the
storefront's and the registry's addresses the metering service gives a buyer refused for
credit.

Generation MUST validate the whole document before it writes, MUST name every problem it
finds, an unknown section or key and a document naming no model among them, and MUST write
nothing where there is one.
It MUST read no network and MUST print no secret. Repeating it on an unchanged document
MUST change no file.

The seller MUST state the image repository and the release whose images the stack runs,
and generation MUST refuse a document without either rather than assume one. Generation
MUST report the tool's own version beside the stated release.

Prices and sales limits MUST be stated in whole units of the settlement token beside the
token's decimals. Generation MUST convert them to base units exactly, MUST refuse a sales
limit finer than a base unit, MUST keep a usage price's fraction of one, and MUST report
both forms. Where a model states no price for cached prompt tokens, generation MUST write
its prompt price for them.

Generation MUST refuse a public address that is not `https` unless the document states
that plain HTTP is allowed. It MUST refuse a document that no longer names a model it
generated before, naming withdrawal as the way to stop selling it, and MUST warn where the
generated files that name those models are missing and others remain. It MUST refuse a
document that names the stack another project than the one it was last generated under,
naming both and what is lost. A withdrawn model MUST
keep its route, disabled, and generation MUST report that keys already sold on it stop
being served.

#### Scenario: A seller generates a stack

- **WHEN** a seller generates from a complete document naming one model
- **THEN** each service's own loader accepts its generated configuration, the storefront
  and the meter trust the authority's generated identity, and the model has one route, one
  meter entry and one offer naming the same service

#### Scenario: A document has several problems

- **WHEN** a document has an unknown section, a blank image release and a sales limit
  finer than a base unit
- **THEN** generation names all three and changes no file

#### Scenario: A price is converted

- **WHEN** a model's prompt price is `0.10` per million tokens in a token of six decimals
- **THEN** its offer states `100000` base units per million prompt tokens, and generation
  reports both forms

#### Scenario: A price is finer than a base unit

- **WHEN** a model's prompt price is `0.075` per million tokens in a token of two decimals
- **THEN** its offer states `7.5` base units per million prompt tokens

#### Scenario: A model states no price for cached prompt tokens

- **WHEN** a model states a prompt price and a completion price alone
- **THEN** its offer prices cached prompt tokens at the prompt price, and generation
  reports that rate

#### Scenario: A document names no model

- **WHEN** a document has no model
- **THEN** generation refuses, saying so, and writes nothing

#### Scenario: A model is removed from the document

- **WHEN** a seller deletes a model generated before and generates again
- **THEN** generation refuses, naming the model and how to withdraw it, and changes no
  file

#### Scenario: A model is withdrawn

- **WHEN** a seller marks a generated model as not enabled and generates again
- **THEN** the route-definitions document holds its route disabled, and generation reports
  that keys already sold on the model stop being served

#### Scenario: The project is renamed

- **WHEN** a seller changes the document's project after generating and generates again
- **THEN** generation refuses, naming both projects and that keys sold on the stack would
  stop working, and changes no file

#### Scenario: A public address is plain HTTP

- **WHEN** the meter's public address is `http` and the document does not allow it
- **THEN** generation refuses, naming the address

### Requirement: A generated seller stack runs the seller's three inference services

The generated stack MUST run the inference authority, the metering service and the
inference storefront from release images, and no registry, chain or model server. A model
server MUST be one the seller names by address, and the stack MUST NOT publish that
address to buyers.

A service in it MUST NOT wait for another to be ready. Where `docker compose stop` or
`docker compose down` stops the whole stack, and where a `docker compose up` replaces the
authority, the metering service MUST be stopped first and MUST have exited. Containers MUST take from their environment only the
variables that select configuration, and the storefront its signing credential. The
metering service's stop period MUST exceed the authority's default usage hold, so that a
stopped meter finishes the requests it is serving and, while the authority answers,
their settles. A change to a file mounted into a service MUST replace that service's
container when the stack is next brought up. The services' databases MUST survive a
container's replacement and a change of the seller's directory's name or place on its
host, and two sellers created on one host MUST NOT share them.

The storefront's and the metering service's ports MUST bind to the host's loopback
address unless the document states another address, and the authority MUST publish no
port.

#### Scenario: A generated stack publishes its models

- **WHEN** a generated stack is brought up beside a registry and a chain it can reach
- **THEN** its three services report healthy, the registry holds an open listing for each
  enabled model, and the metering service lists each one

#### Scenario: A route changes

- **WHEN** a seller changes one model's sales limit, generates again and brings the stack
  up
- **THEN** the authority's container is replaced and the authority holds the changed route

#### Scenario: A stack is stopped while it serves a request

- **WHEN** a seller stops the whole stack with `docker compose stop` while the metering
  service is serving a request
- **THEN** the authority is stopped only after the metering service has finished the
  request, reported its usage and exited

#### Scenario: The seller's directory is renamed

- **WHEN** a seller renames the directory of a stack that has sold keys and brings it up
  again
- **THEN** the authority and the storefront open the databases they had

#### Scenario: The seller states a listen address

- **WHEN** a document states a listen address for the storefront
- **THEN** the storefront's port binds to that address alone

#### Scenario: The host is reached from another machine

- **WHEN** a generated stack runs with its default ports and no ingress
- **THEN** none of its services answers on the host's external addresses

### Requirement: A generated seller holds its own keys

Creating a seller MUST generate a separate signing key for the authority, the metering
service and the storefront, in a directory only the seller's own user can enter, and MUST
refuse a directory that exists. A generated public configuration file MUST hold no secret,
and each service MUST be given only its own secrets. A chain node's address that
carries a key MUST have a place in the storefront's secret overlay, and the document a
created seller holds MUST name that place. Generation MUST refuse a document whose node
address states a user name or a password, and MUST NOT print them.

The wallet key MUST be the seller's own: the tool MUST NOT generate one, and generation
MUST refuse while it is blank or malformed and MUST report the address of the account it
controls.

Creating a seller MUST read the named registry's signed descriptor, MUST verify it, MUST
show the operator and key it names, and MUST record them as the registry's pin. It MUST
refuse a registry of another schema. The pin MUST change only where the seller changes it.

#### Scenario: A seller is created

- **WHEN** a seller creates a directory against an inference registry
- **THEN** it holds three signing keys in a directory closed to other users, and a document
  pinning the registry's authority and key

#### Scenario: The directory exists

- **WHEN** a seller creates a directory that already exists
- **THEN** the command refuses and changes nothing in it

#### Scenario: The wallet key is blank

- **WHEN** a seller generates before supplying the wallet key
- **THEN** generation refuses, naming the file and the setting, and writes nothing

#### Scenario: The node's address carries a key

- **WHEN** a seller states the node's address without its key in the document and whole in
  the storefront's secret overlay, and generates
- **THEN** the storefront uses the overlay's address, and no generated file holds the key

#### Scenario: The registry lists another schema

- **WHEN** a seller names a registry whose descriptor states a compute schema
- **THEN** the command refuses, naming both schemas, and creates nothing

### Requirement: A seller's check states what it observed

The tool MUST offer a check of a running generated stack that changes nothing. Through
the public addresses the document states, it MUST verify the storefront's signed status
against the seller's own storefront identity, MUST report what a degraded status names,
and MUST report each enabled model the metering service does not list. It MUST read the
pinned registry's open listings under the storefront's identity and MUST report each
enabled model they lack, with the storefront's reason where the storefront holds no open
listing for it and reports one, and as not taken by the registry where it holds one. It
MUST report each withdrawn model that the storefront, the registry or the metering service
still offers, and MUST NOT say that nothing is on sale on the document's word alone. It MUST
report generated files that are not what generation would now write, naming them. It
MUST report a public name resolving to a private or loopback address as a problem unless
the seller allows it for that run.

The check MUST report a public address that does not answer as not confirmed from this
host, apart from one that answers with another identity. It MUST report every problem it
finds and MUST fail where there is one, an unconfirmed address included. Before anything
is generated it MUST fail, saying so. It MUST state that it ran from the seller's own
host, and MUST NOT report the stack as reachable from other networks.

#### Scenario: A stack is selling

- **WHEN** a seller checks a stack whose storefront is healthy, and whose enabled models
  the registry lists open and the metering service serves
- **THEN** the check passes, and asks the seller to open a named address from another
  network

#### Scenario: A public name reaches another host

- **WHEN** the storefront's public address is answered by a storefront with another
  identity
- **THEN** the check fails, naming the address

#### Scenario: A model is not listed

- **WHEN** the storefront derives no listing for an enabled model
- **THEN** the check fails, naming the model and the reason the storefront reports

#### Scenario: The registry did not take a listing

- **WHEN** the storefront holds an open listing for an enabled model and the registry
  holds none
- **THEN** the check fails, naming the model and the registry

#### Scenario: A withdrawn model is still on sale

- **WHEN** the document withdraws a model and the storefront still holds its listing open, or
  the registry still lists it, or the metering service still serves it
- **THEN** the check fails, naming the model and where it is still offered

#### Scenario: A change was not generated

- **WHEN** a seller changes a price in the document and checks without generating again
- **THEN** the check fails, naming the generated files that would change and how to apply the
  change

#### Scenario: The storefront is degraded

- **WHEN** the storefront's status reports a settlement mechanism that is not ready
- **THEN** the check fails, naming the mechanism

#### Scenario: A public address does not answer from the seller's host

- **WHEN** a connection from the seller's host to the storefront's public address fails
- **THEN** the check fails, says the address is not confirmed from this host and how to
  test it from another network, and still reports what the registry lists

#### Scenario: A public name resolves to a private address

- **WHEN** the meter's public name resolves to a private address
- **THEN** the check fails, naming the name and the address, unless that run allows private
  addresses

## MODIFIED Requirements

### Requirement: A stack's configuration lives in committed files

Every Compose stack the repository runs — each end-to-end lane and the full local stack — MUST take its configuration from committed overlay, profile and secret-overlay files. A stack the repository runs to prove the inference seller's tool MUST be generated by that tool from committed documents, a committed Compose override and a committed secret overlay, and only the signing keys the tool creates MAY be uncommitted. A Makefile MAY choose which configuration loads, such as the provisioning mode, the runner's profiles, or a release candidate's image suffix, and MUST NOT generate or carry configuration values. A base or domain Compose file MUST carry only values its topology fixes; a deployment's own binds and values MUST be in its overlay, and a base file MUST NOT give a credential or definition document a committed fallback.

#### Scenario: A lane stack is brought up

- **WHEN** a lane target brings its stack up
- **THEN** it names only the lane's Compose files, the run's provisioning mode and, in release-image mode, the candidate's image suffix, and every value the stack reads is in a committed file

#### Scenario: A base stack runs without its overlay

- **WHEN** an operator brings up a base stack file without an overlay binding its credentials
- **THEN** the services that need them refuse to start, and no committed development value is used

#### Scenario: A generated seller stack is brought up

- **WHEN** the target that proves the inference seller's tool brings its stack up
- **THEN** every value the stack reads is in a committed file or rendered by the tool from one, except the signing keys the tool created for that run
